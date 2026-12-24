"""Transactions blueprint - Transaction and tracked-symbol management routes."""

import logging
import json
from urllib.parse import quote, unquote
from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify
from flask_login import login_required, current_user
from decimal import Decimal
from portfolio_app.services.mutation import abort_mutation
from portfolio_app.repositories.read_snapshot import coherent_read
from portfolio_app.repositories.financial_records import load_portfolio_records
from portfolio_app.services import get_services, ValidationError
from portfolio_app.calculators import PortfolioCalculator
from portfolio_app.calculators.financial_snapshots import (
    build_asset_snapshot, build_global_snapshot, sum_dividend_income_details,
)
from portfolio_app.forms import (
    TransactionAddForm, TransactionEditForm, SymbolAddForm, SymbolDeleteForm,
    DividendAddForm, DividendEditForm,
)
from portfolio_app.utils import (
    get_error_message, MESSAGES,
    is_ajax_request, json_response, form_error_response,
)
from config import Config
from portfolio_app import limiter
from portfolio_app.services.transaction_preview import PREVIEW_BODY_BYTES

logger = logging.getLogger(__name__)

# Create blueprint
transactions_bp = Blueprint('transactions', __name__)


@transactions_bp.route('/preview', methods=['POST'])
@login_required
@limiter.limit('120 per minute', key_func=lambda: f'transaction-preview:{current_user.get_id()}',
               error_message='Preview temporarily unavailable.')
def transaction_preview():
    """CSRF-protected advisory read. Never enters financial mutation code."""
    def unavailable(status=400):
        response = jsonify(success=False, error='Preview unavailable.')
        response.status_code = status
        response.headers['Cache-Control'] = 'no-store'
        return response

    if not request.is_json:
        return unavailable()
    if request.content_length is not None and request.content_length > PREVIEW_BODY_BYTES:
        return unavailable(413)
    raw = request.stream.read(PREVIEW_BODY_BYTES + 1)
    if len(raw) > PREVIEW_BODY_BYTES:
        return unavailable(413)
    try:
        data = json.loads(raw)
        result = get_services().transaction_service.preview_transaction(data)
    except (ValueError, TypeError, ArithmeticError, ValidationError, RecursionError):
        return unavailable()
    response = jsonify(success=True, **result)
    response.headers['Cache-Control'] = 'no-store'
    return response


def _decimal_places(value) -> int:
    """Return the number of significant decimal places in a numeric value."""
    if value is None:
        return 0
    d = Decimal(str(value))
    s = format(d, 'f')
    if '.' not in s:
        return 0
    fractional = s.split('.', 1)[1].rstrip('0')
    return len(fractional)


def _asset_key(portfolio, symbol):
    # Punctuation is significant: BRK.B and BRK_B are different ledgers.
    return f'{portfolio.id}:{quote(symbol, safe="")}'


def _holding(portfolio, asset, transactions, symbol_id):
    places = max((_decimal_places(t.price) for t in transactions), default=0)
    places = min(places, 10)
    return {
        'portfolio': portfolio,
        'symbol': asset.symbol,
        'position_status': asset.position_status,
        'html_group_id': _asset_key(portfolio, asset.symbol),
        'transactions': list(reversed(transactions)),
        'transaction_projections': asset.transaction_projections,
        'summary': asset.as_assets_summary(),
        'price_decimal_places': places,
        'average_unit_cost_decimal_places': max(2, places),
        'symbol_id': symbol_id,
    }


def _asset_detail(svc, visible, key):
    """Accept only a canonical link within the current owner's filtered list."""
    identifier, _, encoded = key.partition(':')
    portfolio = next((p for p in visible if str(p.id) == identifier), None)
    symbol = PortfolioCalculator.normalize_symbol(unquote(encoded))
    if not portfolio or not symbol or key != _asset_key(portfolio, symbol):
        return None

    pid = portfolio.id
    tracked = svc.symbol_repo.get_by_portfolio_and_ticker(pid, symbol)
    transactions = svc.transaction_repo.get_by_symbol(pid, symbol)
    dividends = svc.dividend_repo.get_by_symbol(pid, symbol)
    if not (tracked or transactions or dividends):
        return None

    income = sum_dividend_income_details(sorted(dividends, key=lambda row: row.id))
    asset = build_asset_snapshot(symbol, transactions, income.get(symbol, Decimal('0')))
    # Keep the original history tie-breaker for trades on the same calendar day.
    transactions.sort(key=lambda row: row.id)
    return {
        'active_asset': _holding(portfolio, asset, transactions, tracked.id if tracked else None),
        'dividends_by_symbol': {(pid, symbol): dividends},
    }


@coherent_read
def _get_transactions_page_context(portfolio_filter='', asset_key=None):
    """Build either a scoped list or one asset's history in this read snapshot."""
    svc = get_services()
    portfolio_filter = (portfolio_filter or '').strip()
    portfolios = svc.portfolio_repo.get_all()
    visible = [p for p in portfolios if not portfolio_filter or p.name == portfolio_filter]
    context = {
        'portfolios': portfolios,
        'transaction_types': Config.TRANSACTION_TYPES,
        'selected_portfolio': portfolio_filter,
    }
    if asset_key:
        detail = _asset_detail(svc, visible, asset_key)
        return {**context, **detail} if detail else None

    records = load_portfolio_records(
        [p.id for p in visible], user_id=svc.portfolio_repo.user_id, include_trackers=True,
    )
    holdings = []
    snapshots = []
    dividends_by_symbol = {}
    dividend_totals = {}
    for portfolio in visible:
        pid = portfolio.id
        rows = records[pid]
        snapshot = PortfolioCalculator.snapshot_from_records(pid, portfolio.name, rows)
        snapshots.append(snapshot)
        # Include dividend-only and tracked-but-empty symbols without creating rows.
        for symbol in sorted(snapshot.assets.keys() | rows.trackers.keys()):
            holdings.append(_holding(
                portfolio, snapshot.asset(symbol), rows.trades_by_symbol.get(symbol, []),
                rows.trackers.get(symbol),
            ))
        for symbol, amount in snapshot.dividend_income_by_symbol.items():
            dividend_totals[pid, symbol] = amount
        for row in rows.dividends:
            symbol = PortfolioCalculator.normalize_symbol(row.symbol)
            if symbol:
                dividends_by_symbol.setdefault((pid, symbol), []).append(row)

    return {
        **context,
        'holdings': holdings,
        'asset_totals': build_global_snapshot(snapshots).totals,
        'dividends_by_symbol': dividends_by_symbol,
        'dividend_totals': dividend_totals,
    }


@transactions_bp.route('/')
@login_required
def transaction_list():
    """Transactions page."""
    portfolio_filter = request.args.get('portfolio', '')
    ctx = _get_transactions_page_context(portfolio_filter, asset_key=request.args.get('asset'))
    if ctx is None:
        return redirect(url_for('transactions.transaction_list', portfolio=portfolio_filter or None))
    return render_template(
        'assets.html',
        **ctx,
        form_errors={},
        form_values={},
        active_modal=None,
    )


@transactions_bp.route('/add', methods=['POST'])
@login_required
def transaction_add():
    """Add new transaction."""
    try:
        svc = get_services()
        portfolios = svc.portfolio_repo.get_all()

        form = TransactionAddForm(
            request.form, portfolios, entry_validator=svc.transaction_service.validate_entry_symbol,
        )
        if not form.validate():
            if is_ajax_request():
                return json_response(False, errors=form.errors)

            ctx = _get_transactions_page_context()
            return render_template(
                'assets.html',
                **ctx,
                form_errors={'transaction_add': form.errors},
                form_values={'transaction_add': request.form},
                active_modal='addTransactionModal',
            ), 400

        data = form.get_cleaned_data()
        svc.transaction_service.add_transaction(
            portfolio_id=data['portfolio_id'],
            transaction_type=data['transaction_type'],
            symbol=data['symbol'],
            price=data['price'],
            quantity=data['quantity'],
            fees=data['fees'],
            notes=data['notes'],
            date=data.get('date')
        )

        if is_ajax_request():
            return json_response(True, message=MESSAGES['TRANSACTION_ADDED'])

        flash(MESSAGES['TRANSACTION_ADDED'], 'success')
        return redirect(url_for('transactions.transaction_list'))

    except (ValueError, ValidationError) as e:
        abort_mutation()
        if is_ajax_request():
            return form_error_response(get_error_message(e))
        flash(get_error_message(e), 'error')
        return redirect(url_for('transactions.transaction_list'))

    except Exception:
        logger.exception('Failed to add transaction')
        abort_mutation()
        if is_ajax_request():
            return json_response(False, errors={'__all__': MESSAGES['TRANSACTION_ADD_FAILED']})
        flash(MESSAGES['TRANSACTION_ADD_FAILED'], 'error')
        return redirect(url_for('transactions.transaction_list'))


@transactions_bp.route('/edit/<int:transaction_id>', methods=['POST'])
@login_required
def transaction_edit(transaction_id):
    """Edit existing transaction."""
    try:
        svc = get_services()

        transaction = svc.transaction_repo.get_by_id(transaction_id)
        if not transaction:
            if is_ajax_request():
                return json_response(False, errors={'__all__': MESSAGES['TRANSACTION_NOT_FOUND']})
            flash(MESSAGES['TRANSACTION_NOT_FOUND'], 'error')
            return redirect(url_for('transactions.transaction_list'))

        form = TransactionEditForm(
            request.form, transaction_id, transaction.transaction_type, current_symbol=transaction.symbol,
        )
        if not form.validate():
            if is_ajax_request():
                return json_response(False, errors=form.errors)

            ctx = _get_transactions_page_context()
            return render_template(
                'assets.html',
                **ctx,
                form_errors={'transaction_edit': form.errors},
                form_values={'transaction_edit': request.form},
                active_modal='editTransactionModal',
            ), 400

        data = form.get_cleaned_data()
        svc.transaction_service.update_transaction(
            transaction_id=data['transaction_id'],
            price=data.get('price'),
            quantity=data.get('quantity'),
            fees=data.get('fees'),
            notes=data.get('notes'),
            symbol=data.get('symbol'),
            date=form.date_for_edit('edit_date')
        )

        if is_ajax_request():
            return json_response(True, message=MESSAGES['TRANSACTION_UPDATED'])

        flash(MESSAGES['TRANSACTION_UPDATED'], 'success')
        return redirect(url_for('transactions.transaction_list'))

    except (ValueError, ValidationError) as e:
        abort_mutation()
        if is_ajax_request():
            return form_error_response(get_error_message(e))
        flash(get_error_message(e), 'error')
        return redirect(url_for('transactions.transaction_list'))

    except Exception:
        logger.exception('Failed to edit transaction %s', transaction_id)
        abort_mutation()
        if is_ajax_request():
            return json_response(False, errors={'__all__': MESSAGES['TRANSACTION_UPDATE_FAILED']})
        flash(MESSAGES['TRANSACTION_UPDATE_FAILED'], 'error')
        return redirect(url_for('transactions.transaction_list'))


@transactions_bp.route('/delete/<int:transaction_id>', methods=['POST'])
@login_required
def transaction_delete(transaction_id):
    """Delete transaction."""
    try:
        svc = get_services()
        svc.transaction_service.delete_transaction(transaction_id)

        if is_ajax_request():
            return json_response(True, message=MESSAGES['TRANSACTION_REMOVED'])
        flash(MESSAGES['TRANSACTION_REMOVED'], 'success')

    except (ValueError, ValidationError) as e:
        abort_mutation()
        if is_ajax_request():
            return json_response(False, errors={'__all__': get_error_message(e)})
        flash(get_error_message(e), 'error')

    except Exception:
        logger.exception('Failed to delete transaction %s', transaction_id)
        abort_mutation()
        if is_ajax_request():
            return json_response(False, errors={'__all__': MESSAGES['TRANSACTION_DELETE_FAILED']})
        flash(MESSAGES['TRANSACTION_DELETE_FAILED'], 'error')

    return redirect(url_for('transactions.transaction_list'))


@transactions_bp.route('/dividends/add', methods=['POST'])
@login_required
def dividend_add():
    """Add a new dividend dividend_income record."""
    try:
        svc = get_services()
        portfolios = svc.portfolio_repo.get_all()

        form = DividendAddForm(
            request.form, portfolios, entry_validator=svc.transaction_service.validate_entry_symbol,
        )
        if not form.validate():
            if is_ajax_request():
                return json_response(False, errors=form.errors)

            ctx = _get_transactions_page_context()
            return render_template(
                'assets.html',
                **ctx,
                form_errors={'dividend_add': form.errors},
                form_values={'dividend_add': request.form},
                active_modal='addDividendModal',
            ), 400

        data = form.get_cleaned_data()
        svc.transaction_service.add_dividend(
            portfolio_id=data['portfolio_id'],
            symbol=data['symbol'],
            amount=data['amount'],
            date=data['date'],
            notes=data.get('notes', ''),
        )

        if is_ajax_request():
            return json_response(True, message=MESSAGES['DIVIDEND_ADDED'])

        flash(MESSAGES['DIVIDEND_ADDED'], 'success')
        return redirect(url_for('transactions.transaction_list'))

    except (ValueError, ValidationError) as e:
        abort_mutation()
        if is_ajax_request():
            return json_response(False, errors={'__all__': get_error_message(e)})
        flash(get_error_message(e), 'error')
        return redirect(url_for('transactions.transaction_list'))

    except Exception:
        logger.exception('Failed to add dividend')
        abort_mutation()
        if is_ajax_request():
            return json_response(False, errors={'__all__': MESSAGES['DIVIDEND_ADD_FAILED']})
        flash(MESSAGES['DIVIDEND_ADD_FAILED'], 'error')
        return redirect(url_for('transactions.transaction_list'))


@transactions_bp.route('/dividends/edit/<int:dividend_id>', methods=['POST'])
@login_required
def dividend_edit(dividend_id):
    """Edit an existing dividend."""
    try:
        svc = get_services()

        dividend = svc.dividend_repo.get_by_id(dividend_id)
        if not dividend:
            if is_ajax_request():
                return json_response(False, errors={'__all__': MESSAGES['DIVIDEND_NOT_FOUND']})
            flash(MESSAGES['DIVIDEND_NOT_FOUND'], 'error')
            return redirect(url_for('transactions.transaction_list'))

        form = DividendEditForm(request.form, dividend_id)
        if not form.validate():
            if is_ajax_request():
                return json_response(False, errors=form.errors)
            # Non-AJAX fallback: re-render with errors instead of the
            # old flash+redirect, which surfaced a toast for a per-field
            # validation problem and lost the modal's open state.
            ctx = _get_transactions_page_context()
            return render_template(
                'assets.html',
                **ctx,
                form_errors={'dividend_edit': form.errors},
                form_values={'dividend_edit': request.form},
                active_modal='editDividendModal',
                modal_data={'dividend_id': dividend_id},
            ), 400

        data = form.get_cleaned_data()
        svc.transaction_service.update_dividend(
            dividend_id=data['dividend_id'],
            amount=data.get('amount'),
            date=form.date_for_edit('edit_date'),
            notes=data.get('notes'),
        )

        if is_ajax_request():
            return json_response(True, message=MESSAGES['DIVIDEND_UPDATED'])

        flash(MESSAGES['DIVIDEND_UPDATED'], 'success')
        return redirect(url_for('transactions.transaction_list'))

    except (ValueError, ValidationError) as e:
        abort_mutation()
        if is_ajax_request():
            return form_error_response(get_error_message(e))
        flash(get_error_message(e), 'error')
        return redirect(url_for('transactions.transaction_list'))

    except Exception:
        logger.exception('Failed to edit dividend %s', dividend_id)
        abort_mutation()
        if is_ajax_request():
            return json_response(False, errors={'__all__': MESSAGES['DIVIDEND_UPDATE_FAILED']})
        flash(MESSAGES['DIVIDEND_UPDATE_FAILED'], 'error')
        return redirect(url_for('transactions.transaction_list'))


@transactions_bp.route('/dividends/delete/<int:dividend_id>', methods=['POST'])
@login_required
def dividend_delete(dividend_id):
    """Delete a dividend."""
    try:
        svc = get_services()
        svc.transaction_service.delete_dividend(dividend_id)

        if is_ajax_request():
            return json_response(True, message=MESSAGES['DIVIDEND_REMOVED'])
        flash(MESSAGES['DIVIDEND_REMOVED'], 'success')

    except ValueError as e:
        abort_mutation()
        if is_ajax_request():
            return json_response(False, errors={'__all__': get_error_message(e)})
        flash(get_error_message(e), 'error')

    except Exception:
        logger.exception('Failed to delete dividend %s', dividend_id)
        abort_mutation()
        if is_ajax_request():
            return json_response(False, errors={'__all__': MESSAGES['DIVIDEND_DELETE_FAILED']})
        flash(MESSAGES['DIVIDEND_DELETE_FAILED'], 'error')

    return redirect(url_for('transactions.transaction_list'))


@transactions_bp.route('/symbols/add', methods=['POST'])
@login_required
def symbol_add():
    """Track a new symbol."""
    try:
        svc = get_services()
        portfolios = svc.portfolio_repo.get_all()

        form = SymbolAddForm(request.form, portfolios)
        if not form.validate():
            if is_ajax_request():
                return json_response(False, errors=form.errors)
            ctx = _get_transactions_page_context()
            return render_template(
                'assets.html',
                **ctx,
                form_errors={'symbol_add': form.errors},
                form_values={'symbol_add': request.form},
                active_modal='addSymbolModal',
            ), 400

        data = form.get_cleaned_data()
        svc.transaction_service.add_symbol(
            portfolio_id=data['portfolio_id'],
            symbol=data['symbol']
        )

        msg = MESSAGES['SYMBOL_ADDED'].format(symbol=data['symbol'])
        if is_ajax_request():
            return json_response(True, message=msg)
        flash(msg, 'success')
        return redirect(url_for('transactions.transaction_list'))

    except ValueError as e:
        abort_mutation()
        if is_ajax_request():
            return json_response(False, errors={'__all__': get_error_message(e)})
        flash(get_error_message(e), 'error')
        return redirect(url_for('transactions.transaction_list'))

    except Exception:
        logger.exception('Failed to track symbol')
        abort_mutation()
        if is_ajax_request():
            return json_response(False, errors={'__all__': MESSAGES['SYMBOL_ADD_FAILED']})
        flash(MESSAGES['SYMBOL_ADD_FAILED'], 'error')
        return redirect(url_for('transactions.transaction_list'))


@transactions_bp.route('/symbols/delete', methods=['POST'])
@login_required
def symbol_delete():
    """Stop tracking a symbol."""
    try:
        svc = get_services()

        form = SymbolDeleteForm(request.form)
        if not form.validate():
            if is_ajax_request():
                return json_response(False, errors={'__all__': MESSAGES['INVALID_REQUEST']})
            flash(MESSAGES['INVALID_REQUEST'], 'error')
            return redirect(url_for('transactions.transaction_list'))

        data = form.get_cleaned_data()
        svc.transaction_service.delete_symbol(
            portfolio_id=data['portfolio_id'],
            symbol=data['symbol']
        )

        if is_ajax_request():
            return json_response(True, message=MESSAGES['SYMBOL_REMOVED'])
        flash(MESSAGES['SYMBOL_REMOVED'], 'success')

    except ValueError as e:
        abort_mutation()
        if is_ajax_request():
            return json_response(False, errors={'__all__': get_error_message(e)})
        flash(get_error_message(e), 'error')

    except Exception:
        logger.exception('Failed to stop tracking symbol')
        abort_mutation()
        if is_ajax_request():
            return json_response(False, errors={'__all__': MESSAGES['SYMBOL_DELETE_FAILED']})
        flash(MESSAGES['SYMBOL_DELETE_FAILED'], 'error')

    return redirect(url_for('transactions.transaction_list'))
