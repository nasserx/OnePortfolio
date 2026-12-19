"""Portfolios blueprint - Portfolio management routes."""

import logging
from flask import Blueprint, render_template, request, redirect, url_for, flash
from flask_login import login_required, current_user
from portfolio_app.services.mutation import abort_mutation
from portfolio_app.repositories.read_snapshot import coherent_read
from portfolio_app.repositories.financial_records import load_portfolio_records
from portfolio_app.services import get_services, ValidationError
from portfolio_app.forms import (
    PortfolioAddForm,
    PortfolioRenameForm,
    PortfolioDepositForm,
    PortfolioWithdrawForm,
    PortfolioEventEditForm,
    PortfolioEventDeleteForm,
)
from portfolio_app.calculators.portfolio_calculator import PortfolioCalculator
from portfolio_app.calculators.portfolio_history import build_portfolio_entries
from portfolio_app.forms.transfer_form import TransferForm
from portfolio_app.forms.history_form import HistoryRemovalForm
from portfolio_app.utils import (
    get_error_message, get_first_form_error, MESSAGES,
    is_ajax_request, json_response, form_error_response,
)

logger = logging.getLogger(__name__)

portfolios_bp = Blueprint('portfolios', __name__)


@coherent_read
def _get_portfolios_page_context():
    """Build context data for the portfolios page."""
    svc = get_services()
    portfolios = svc.portfolio_repo.get_all()
    uid = svc.portfolio_repo.user_id
    records = load_portfolio_records([p.id for p in portfolios], user_id=uid)
    names = {p.id: p.name for p in portfolios}

    portfolio_details = []
    for portfolio in portfolios:
        rows = records[portfolio.id]
        events = build_portfolio_entries(portfolio.id, rows.events, rows.transfers, names)
        snapshot = PortfolioCalculator.snapshot_from_records(portfolio.id, portfolio.name, rows)
        portfolio_details.append({
            'portfolio': portfolio,
            'events': events,
            'net_contributions': snapshot.net_contributions,
            'cash_balance': snapshot.cash_balance,
            'position_cost_basis': snapshot.transactions['position_cost_basis'],
            'realized_trading_pnl': snapshot.transactions['realized_trading_pnl'],
            'dividend_income': snapshot.dividend_income,
            **snapshot.metrics,
        })

    return {
        'portfolios': portfolios,
        'portfolio_details': portfolio_details,
    }


def _portfolio_modal_data(portfolio_id):
    svc = get_services()
    portfolio = svc.portfolio_repo.get_by_id(portfolio_id)
    if not portfolio:
        return {'portfolio_id': portfolio_id}

    return {
        'portfolio_id': portfolio.id,
        'name': portfolio.name,
    }


@portfolios_bp.route('/')
@login_required
def portfolios_list():
    """Portfolios page."""
    ctx = _get_portfolios_page_context()
    return render_template(
        'portfolios.html',
        **ctx,
        form_errors={},
        form_values={},
        active_modal=None,
        modal_data=None,
    )


@portfolios_bp.route('/add', methods=['POST'])
@login_required
def portfolios_add():
    """Create new portfolio."""
    try:
        svc = get_services()
        existing_names = svc.portfolio_repo.get_existing_names()

        form = PortfolioAddForm(request.form, existing_names)
        if not form.validate():
            if is_ajax_request():
                return json_response(False, errors=form.errors)

            ctx = _get_portfolios_page_context()
            return render_template(
                'portfolios.html',
                **ctx,
                form_errors={'portfolios_add': form.errors},
                form_values={'portfolios_add': request.form},
                active_modal='newPortfolioModal',
            ), 400

        data = form.get_cleaned_data()
        svc.portfolio_service.create_portfolio(name=data['name'], user_id=current_user.id)

        if is_ajax_request():
            return json_response(True, message=MESSAGES['PORTFOLIO_CREATED'])

        flash(MESSAGES['PORTFOLIO_CREATED'], 'success')
        return redirect(url_for('portfolios.portfolios_list'))

    except ValueError as e:
        abort_mutation()
        if is_ajax_request():
            return json_response(False, errors={'__all__': get_error_message(e)})

        ctx = _get_portfolios_page_context()
        return render_template(
            'portfolios.html',
            **ctx,
            form_errors={'portfolios_add': {'__all__': str(e)}},
            form_values={'portfolios_add': request.form},
            active_modal='newPortfolioModal',
        ), 400

    except Exception:
        logger.exception('Failed to add portfolio')
        abort_mutation()

        if is_ajax_request():
            return json_response(False, errors={'__all__': MESSAGES['PORTFOLIO_ADD_FAILED']})

        ctx = _get_portfolios_page_context()
        return render_template(
            'portfolios.html',
            **ctx,
            form_errors={'portfolios_add': {'__all__': MESSAGES['PORTFOLIO_ADD_FAILED']}},
            form_values={'portfolios_add': request.form},
            active_modal='newPortfolioModal',
        ), 400


@portfolios_bp.route('/rename/<int:portfolio_id>', methods=['POST'])
@login_required
def portfolios_rename(portfolio_id):
    """Rename a portfolio owned by the current user."""
    try:
        svc = get_services()
        portfolio = svc.portfolio_repo.get_by_id(portfolio_id)
        if not portfolio:
            raise ValueError(MESSAGES['PORTFOLIO_NOT_FOUND'])

        existing_names = [
            existing.name
            for existing in svc.portfolio_repo.get_all()
            if existing.id != portfolio.id
        ]
        form = PortfolioRenameForm(request.form, existing_names)
        if not form.validate():
            if is_ajax_request():
                return json_response(False, errors=form.errors)

            ctx = _get_portfolios_page_context()
            return render_template(
                'portfolios.html',
                **ctx,
                form_errors={'portfolio_rename': form.errors},
                form_values={'portfolio_rename': request.form},
                active_modal='renamePortfolioModal',
                modal_data={'portfolio_id': portfolio.id, 'name': portfolio.name},
            ), 400

        svc.portfolio_service.rename_portfolio(
            portfolio_id=portfolio.id,
            name=form.get_cleaned_data()['name'],
        )

        if is_ajax_request():
            return json_response(True, message=MESSAGES['PORTFOLIO_RENAMED'])

        flash(MESSAGES['PORTFOLIO_RENAMED'], 'success')
        return redirect(url_for('portfolios.portfolios_list'))

    except ValueError as e:
        abort_mutation()
        message = get_error_message(e)
        if is_ajax_request():
            return form_error_response(message)

        flash(message, 'error')
        return redirect(url_for('portfolios.portfolios_list'))

    except Exception:
        logger.exception('Failed to rename portfolio %s', portfolio_id)
        abort_mutation()

        if is_ajax_request():
            return json_response(False, errors={'__all__': MESSAGES['PORTFOLIO_RENAME_FAILED']})

        flash(MESSAGES['PORTFOLIO_RENAME_FAILED'], 'error')
        return redirect(url_for('portfolios.portfolios_list'))

@portfolios_bp.route('/delete/<int:portfolio_id>', methods=['POST'])
@login_required
def portfolios_delete(portfolio_id):
    """Delete portfolio. Returns JSON for AJAX so the Confirm Remove
    modal can surface failures inline (matching the behaviour of every
    other delete dialog in the app)."""
    try:
        svc = get_services()
        svc.portfolio_service.delete_portfolio(portfolio_id)
        if is_ajax_request():
            return json_response(True, message=MESSAGES['PORTFOLIO_REMOVED'])
        flash(MESSAGES['PORTFOLIO_REMOVED'], 'success')

    except ValueError as e:
        abort_mutation()
        if is_ajax_request():
            return json_response(False, errors={'__all__': get_error_message(e)})
        flash(get_error_message(e), 'error')

    except Exception:
        logger.exception('Failed to delete portfolio %s', portfolio_id)
        abort_mutation()
        if is_ajax_request():
            return json_response(
                False, errors={'__all__': MESSAGES['PORTFOLIO_DELETE_FAILED']},
            )
        flash(MESSAGES['PORTFOLIO_DELETE_FAILED'], 'error')

    return redirect(url_for('portfolios.portfolios_list'))


@portfolios_bp.route('/deposit/<int:portfolio_id>', methods=['POST'])
@login_required
def portfolios_deposit(portfolio_id):
    """Deposit funds into a portfolio."""
    try:
        svc = get_services()

        form = PortfolioDepositForm(request.form, portfolio_id)
        if not form.validate():
            if is_ajax_request():
                return json_response(False, errors=form.errors)

            ctx = _get_portfolios_page_context()
            return render_template(
                'portfolios.html',
                **ctx,
                form_errors={'portfolios_deposit': form.errors},
                form_values={'portfolios_deposit': request.form},
                active_modal='fundingModal',
                modal_data={**_portfolio_modal_data(portfolio_id), 'kind': 'deposit'},
            ), 400

        data = form.get_cleaned_data()
        svc.portfolio_service.deposit_funds(
            portfolio_id=data['portfolio_id'],
            amount_delta=data['amount_delta'],
            notes=data.get('notes'),
            date=data.get('date')
        )

        if is_ajax_request():
            return json_response(True, message=MESSAGES['DEPOSIT_SUCCESSFUL'])

        flash(MESSAGES['DEPOSIT_SUCCESSFUL'], 'success')
        return redirect(url_for('portfolios.portfolios_list'))

    except ValueError as e:
        abort_mutation()
        if is_ajax_request():
            return json_response(False, errors={'__all__': get_error_message(e)})

        flash(get_error_message(e), 'error')
        return redirect(url_for('portfolios.portfolios_list'))

    except Exception:
        logger.exception('Failed to deposit to portfolio %s', portfolio_id)
        abort_mutation()

        if is_ajax_request():
            return json_response(False, errors={'__all__': MESSAGES['DEPOSIT_FAILED']})

        flash(MESSAGES['DEPOSIT_FAILED'], 'error')
        return redirect(url_for('portfolios.portfolios_list'))


@portfolios_bp.route('/withdraw/<int:portfolio_id>', methods=['POST'])
@login_required
def portfolios_withdraw(portfolio_id):
    """Withdraw funds from a portfolio."""
    try:
        svc = get_services()

        form = PortfolioWithdrawForm(request.form, portfolio_id)
        if not form.validate():
            if is_ajax_request():
                return json_response(False, errors=form.errors)

            ctx = _get_portfolios_page_context()
            return render_template(
                'portfolios.html',
                **ctx,
                form_errors={'portfolios_withdraw': form.errors},
                form_values={'portfolios_withdraw': request.form},
                active_modal='fundingModal',
                modal_data={**_portfolio_modal_data(portfolio_id), 'kind': 'withdraw'},
            ), 400

        data = form.get_cleaned_data()
        svc.portfolio_service.withdraw_funds(
            portfolio_id=data['portfolio_id'],
            amount_delta=data['amount_delta'],
            notes=data.get('notes'),
            date=data.get('date')
        )

        if is_ajax_request():
            return json_response(True, message=MESSAGES['WITHDRAWAL_SUCCESSFUL'])

        flash(MESSAGES['WITHDRAWAL_SUCCESSFUL'], 'success')
        return redirect(url_for('portfolios.portfolios_list'))

    except ValueError as e:
        abort_mutation()
        if is_ajax_request():
            return form_error_response(get_error_message(e))

        flash(get_error_message(e), 'error')
        return redirect(url_for('portfolios.portfolios_list'))

    except Exception:
        logger.exception('Failed to withdraw from portfolio %s', portfolio_id)
        abort_mutation()

        if is_ajax_request():
            return json_response(False, errors={'__all__': MESSAGES['WITHDRAWAL_FAILED']})

        flash(MESSAGES['WITHDRAWAL_FAILED'], 'error')
        return redirect(url_for('portfolios.portfolios_list'))


@portfolios_bp.route('/events/edit/<int:event_id>', methods=['POST'])
@login_required
def portfolios_event_edit(event_id):
    """Edit portfolio event."""
    try:
        svc = get_services()

        event = svc.portfolio_event_repo.get_by_id(event_id)
        if not event:
            if is_ajax_request():
                return json_response(
                    False, errors={'__all__': MESSAGES['CASH_EVENT_NOT_FOUND']},
                )
            flash(MESSAGES['CASH_EVENT_NOT_FOUND'], 'error')
            return redirect(url_for('portfolios.portfolios_list'))

        form = PortfolioEventEditForm(request.form, event_id, event.event_type)
        if not form.validate():
            if is_ajax_request():
                return json_response(False, errors=form.errors)

            ctx = _get_portfolios_page_context()
            return render_template(
                'portfolios.html',
                **ctx,
                form_errors={'portfolio_event_edit': form.errors},
                form_values={'portfolio_event_edit': request.form},
                active_modal='editPortfolioEventModal',
                modal_data={'event_id': event_id},
            ), 400

        data = form.get_cleaned_data()
        amount = data['amount_delta']
        event_type = event.event_type
        if event_type == 'Withdrawal':
            amount = amount.copy_negate()
        svc.portfolio_service.update_portfolio_event(
            event_id=data['event_id'],
            amount_delta=amount,
            notes=data.get('notes'),
            date=form.date_for_edit('date')
        )

        if is_ajax_request():
            return json_response(True, message=MESSAGES['TRANSACTION_UPDATED'])

        flash(MESSAGES['TRANSACTION_UPDATED'], 'success')
        return redirect(url_for('portfolios.portfolios_list'))

    except ValueError as e:
        abort_mutation()
        if is_ajax_request():
            return form_error_response(get_error_message(e))
        flash(get_error_message(e), 'error')

    except Exception:
        logger.exception('Failed to edit event %s', event_id)
        abort_mutation()
        if is_ajax_request():
            return json_response(False, errors={'__all__': MESSAGES['CASH_EVENT_UPDATE_FAILED']})
        flash(MESSAGES['CASH_EVENT_UPDATE_FAILED'], 'error')

    return redirect(url_for('portfolios.portfolios_list'))


@portfolios_bp.route('/withdrawal-max/<int:portfolio_id>')
@login_required
def portfolios_withdrawal_max(portfolio_id):
    """Date-aware executable amount; no monetary arithmetic in this route."""
    form = PortfolioWithdrawForm({
        'amount_delta': '1', 'withdraw_date': request.args.get('date', ''),
        'user_timezone': request.args.get('user_timezone', ''),
    }, portfolio_id)
    if not form.validate():
        return json_response(False, errors=form.errors)
    try:
        amount = get_services().portfolio_service.cash_account.withdrawal_max(
            portfolio_id, form.get_cleaned_data()['date'],
        )
        response, status = json_response(True, amount=amount)
        response.headers['Cache-Control'] = 'no-store'
        return response, status
    except ValueError as exc:
        return json_response(False, errors={'__all__': get_error_message(exc)})


@portfolios_bp.route('/transfers/add', methods=['POST'])
@portfolios_bp.route('/transfers/edit/<int:transfer_id>', methods=['POST'])
@login_required
def portfolios_transfer_save(transfer_id=None):
    try:
        svc = get_services()
        form = TransferForm(request.form, svc.portfolio_repo.get_all())
        if not form.validate():
            if is_ajax_request():
                return json_response(False, errors=form.errors)
            return render_template(
                'portfolios.html', **_get_portfolios_page_context(),
                form_errors={'portfolio_transfer': form.errors},
                restored_transfer={
                    'id': transfer_id,
                    **{field: request.form.get(field, '') for field in (
                        'source_portfolio_id', 'destination_portfolio_id',
                        'amount', 'date', 'notes',
                    )},
                },
            ), 400
        values = form.get_cleaned_data()
        if transfer_id is None:
            transfer = svc.transfer_service.create(**values)
        else:
            changes = {**values, 'date': form.date_for_edit('date')}
            transfer = svc.transfer_service.update(transfer_id, **changes)
        if is_ajax_request():
            return json_response(True, message=MESSAGES['TRANSFER_SAVED'], transfer=transfer.to_dict())
        flash(MESSAGES['TRANSFER_SAVED'], 'success')
    except ValueError as exc:
        abort_mutation()
        if is_ajax_request():
            return json_response(False, errors={'__all__': get_error_message(exc)})
        flash(get_error_message(exc), 'error')
    except Exception:
        abort_mutation()
        logger.exception('Transfer mutation failed')
        if is_ajax_request():
            return json_response(False, errors={'__all__': MESSAGES['TRANSFER_FAILED']})
        flash(MESSAGES['TRANSFER_FAILED'], 'error')
    return redirect(url_for('portfolios.portfolios_list'))


@portfolios_bp.route('/transfers/delete/<int:transfer_id>', methods=['POST'])
@login_required
def portfolios_transfer_delete(transfer_id):
    try:
        get_services().transfer_service.delete(transfer_id)
        if is_ajax_request():
            return json_response(True, message=MESSAGES['TRANSFER_REMOVED'])
        flash(MESSAGES['TRANSFER_REMOVED'], 'success')
    except ValueError as exc:
        abort_mutation()
        if is_ajax_request():
            return json_response(False, errors={'__all__': get_error_message(exc)})
        flash(get_error_message(exc), 'error')
    except Exception:
        abort_mutation()
        logger.exception('Transfer deletion failed')
        if is_ajax_request():
            return json_response(False, errors={'__all__': MESSAGES['TRANSFER_FAILED']})
        flash(MESSAGES['TRANSFER_FAILED'], 'error')
    return redirect(url_for('portfolios.portfolios_list'))


@portfolios_bp.route('/events/delete/<int:event_id>', methods=['POST'])
@login_required
def portfolios_event_delete(event_id):
    """Delete portfolio event.

    Returns JSON for AJAX modal submissions so the confirm-remove dialog
    can surface ``CASH_ALREADY_SPENT`` (and other ValueError messages)
    inline as a banner — without this branch the user got a full-page
    redirect with a flash message instead, hiding the reason behind a
    page reload.
    """
    try:
        svc = get_services()

        event = svc.portfolio_event_repo.get_by_id(event_id)
        if not event:
            if is_ajax_request():
                return json_response(
                    False, errors={'__all__': MESSAGES['CASH_EVENT_NOT_FOUND']},
                )
            flash(MESSAGES['CASH_EVENT_NOT_FOUND'], 'error')
            return redirect(url_for('portfolios.portfolios_list'))

        event_type = event.event_type
        form = PortfolioEventDeleteForm(request.form, event_id, event_type)
        if not form.validate():
            first_err = get_first_form_error(form.errors)
            if is_ajax_request():
                return json_response(False, errors={'__all__': first_err})
            flash(first_err, 'error')
            return redirect(url_for('portfolios.portfolios_list'))

        svc.portfolio_service.delete_portfolio_event(event_id)

        if is_ajax_request():
            return json_response(True, message=MESSAGES['TRANSACTION_REMOVED'])
        flash(MESSAGES['TRANSACTION_REMOVED'], 'success')

    except ValueError as e:
        abort_mutation()
        if is_ajax_request():
            return json_response(False, errors={'__all__': get_error_message(e)})
        flash(get_error_message(e), 'error')

    except Exception:
        logger.exception('Failed to delete event %s', event_id)
        abort_mutation()
        if is_ajax_request():
            return json_response(
                False, errors={'__all__': MESSAGES['CASH_EVENT_DELETE_FAILED']},
            )
        flash(MESSAGES['CASH_EVENT_DELETE_FAILED'], 'error')

    return redirect(url_for('portfolios.portfolios_list'))


@portfolios_bp.route('/history/remove', methods=['POST'])
@login_required
def remove_history():
    form = HistoryRemovalForm(request.form)
    if not form.validate():
        return form_error_response(MESSAGES['INVALID_REQUEST'])
    try:
        count = get_services().history_service.remove(**form.get_cleaned_data())
    except (ValueError, ValidationError) as exc:
        abort_mutation()
        message = str(exc)
        return form_error_response(message if message in MESSAGES.values() else MESSAGES['OPERATION_FAILED'])
    return json_response(True, message='Entry removed.' if count == 1 else f'{count} entries removed.')
