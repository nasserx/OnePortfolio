"""Transactions blueprint - Transaction and tracked-symbol management routes."""

import logging
import json
from urllib.parse import quote
from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify
from flask_login import login_required, current_user
from decimal import Decimal
from sqlalchemy.exc import OperationalError
from portfolio_app.services.mutation import abort_mutation
from portfolio_app.repositories.read_snapshot import coherent_read
from portfolio_app.services import get_services, ValidationError
from portfolio_app.calculators import PortfolioCalculator
from portfolio_app.calculators.financial_snapshots import build_global_snapshot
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


@coherent_read
def _get_transactions_page_context(portfolio_filter=''):
    """Build context data for the transactions page."""
    svc = get_services()
    portfolio_repo, transaction_repo, symbol_repo = svc.portfolio_repo, svc.transaction_repo, svc.symbol_repo
    portfolio_filter = (portfolio_filter or '').strip()
    portfolios = portfolio_repo.get_all()
    holdings = []
    snapshots = {}

    for portfolio in portfolios:
        if portfolio_filter and portfolio.name != portfolio_filter:
            continue

        snapshot = PortfolioCalculator.get_portfolio_snapshot(
            portfolio.id, user_id=portfolio_repo.user_id,
        )
        snapshots[portfolio.id] = snapshot
        # Include accepted dividend-only assets without inventing holdings or
        # tracked-symbol records. Canonical assets already union trades/dividends.
        tracked_symbols = set(snapshot.assets)
        tracked_by_ticker = {}

        try:
            portfolio_symbols = symbol_repo.get_by_portfolio_id(portfolio.id)
            for s in portfolio_symbols:
                sym_norm = PortfolioCalculator.normalize_symbol(s.symbol)
                if sym_norm:
                    tracked_by_ticker[sym_norm] = s
                    tracked_symbols.add(sym_norm)
        except OperationalError:
            tracked_by_ticker = {}

        portfolio_transactions = transaction_repo.get_by_portfolio_id(portfolio.id)

        transactions_by_symbol = {}
        for t in portfolio_transactions:
            sym_norm = PortfolioCalculator.normalize_symbol(t.symbol)
            if not sym_norm:
                continue
            transactions_by_symbol.setdefault(sym_norm, []).append(t)
            tracked_symbols.add(sym_norm)

        for sym_norm in sorted(tracked_symbols):
            transactions = transactions_by_symbol.get(sym_norm, [])
            transactions_desc = list(reversed(transactions))

            price_decimal_places = max((_decimal_places(t.price) for t in transactions), default=0)
            price_decimal_places = max(0, min(int(price_decimal_places), 10))

            average_unit_cost_decimal_places = max(2, price_decimal_places)
            asset = snapshot.asset(sym_norm)
            summary = asset.as_assets_summary()

            # Preserve punctuation: BRK.B and BRK_B must target different ledgers.
            html_group_id = f'{portfolio.id}:{quote(sym_norm, safe="")}'
            tracked = tracked_by_ticker.get(sym_norm)
            holdings.append({
                'portfolio': portfolio,
                'symbol': sym_norm,
                'html_group_id': html_group_id,
                'transactions': transactions_desc,
                'transaction_projections': asset.transaction_projections,
                'summary': summary,
                'price_decimal_places': price_decimal_places,
                'average_unit_cost_decimal_places': average_unit_cost_decimal_places,
                'symbol_id': tracked.id if tracked else None,
            })

    # Load dividends grouped by (portfolio_id, symbol) — single query for all portfolios
    visible_portfolio_ids = [p.id for p in portfolios if not portfolio_filter or p.name == portfolio_filter]
    dividends_by_symbol: dict = {}
    dividend_totals = {
        (pid, symbol): dividend_income
        for pid, snapshot in snapshots.items()
        for symbol, dividend_income in snapshot.dividend_income_by_symbol.items()
    }
    for div in svc.dividend_repo.get_by_portfolio_ids(visible_portfolio_ids):
        sym = PortfolioCalculator.normalize_symbol(div.symbol)
        if not sym:
            logger.debug('Dividend id=%s has no symbol, skipping display', div.id)
            continue
        key = (div.portfolio_id, sym)
        dividends_by_symbol.setdefault(key, []).append(div)

    return {
        'holdings': holdings,
        'asset_totals': build_global_snapshot(snapshots.values()).totals,
        'portfolios': portfolios,
        'transaction_types': Config.TRANSACTION_TYPES,
        'selected_portfolio': portfolio_filter,
        'dividends_by_symbol': dividends_by_symbol,
        'dividend_totals': dividend_totals,
    }


@transactions_bp.route('/')
@login_required
def transaction_list():
    """Transactions page."""
    portfolio_filter = request.args.get('portfolio', '')
    ctx = _get_transactions_page_context(portfolio_filter)
    asset_key = request.args.get('asset')
    if asset_key:
        # Resolve the opaque key against this user's already filtered holdings.
        selected = next((item for item in ctx['holdings'] if item['html_group_id'] == asset_key), None)
        if selected is None:
            return redirect(url_for('transactions.transaction_list', portfolio=portfolio_filter or None))
        ctx['active_asset'] = selected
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

        form = TransactionAddForm(request.form, portfolios)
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

        form = TransactionEditForm(request.form, transaction_id, transaction.transaction_type)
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
            date=data.get('date')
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

        form = DividendAddForm(request.form, portfolios)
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
            date=data.get('date'),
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
