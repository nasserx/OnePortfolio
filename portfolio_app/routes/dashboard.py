"""Dashboard blueprint - Portfolio summary and API endpoints."""

import logging
from flask import Blueprint, render_template, jsonify, request, Response, redirect, url_for
from flask.typing import ResponseReturnValue
from flask_login import login_required, current_user
from portfolio_app.forms.transaction_forms import TransactionDateForm
from portfolio_app.utils.decimal_utils import decimal_json, decimal_text, sell_max_text
from portfolio_app.services import get_services
from portfolio_app.services.overview_service import OverviewService
from portfolio_app.calculators import PortfolioCalculator
from portfolio_app.calculators.allocation_charts import build_allocation_chart_data
from portfolio_app.utils.messages import MESSAGES

logger = logging.getLogger(__name__)

# Create blueprint
dashboard_bp = Blueprint('dashboard', __name__)


@dashboard_bp.route('/')
def index() -> ResponseReturnValue:
    """Landing page for guests, dashboard for authenticated users."""
    if not current_user.is_authenticated:
        return render_template('landing.html', landing_preview=decimal_json(OverviewService.get_landing_preview()))

    svc = get_services()
    snapshot = svc.overview_service.get_financial_snapshot()
    portfolios, book_value = snapshot.as_portfolio_summary()
    portfolio_summary = portfolios
    totals = dict(snapshot.totals)
    selected = None
    if 'portfolio_id' in request.args:
        # Resolve the selection only within this user's existing snapshot.
        portfolio_id = request.args.get('portfolio_id', type=int)
        selected = next((row for row in portfolios if row['id'] == portfolio_id), None)
        if selected is None:
            return redirect(url_for('dashboard.index'))
        portfolio_summary = [selected]
        totals = selected
        book_value = selected['book_value']

    return render_template(
        'index.html',
        portfolios=portfolios,
        selected_portfolio=selected,
        portfolio_summary=portfolio_summary,
        book_value=book_value,
        totals=totals,
        chart_data=build_allocation_chart_data(portfolio_summary),
    )


@dashboard_bp.route('/api/portfolio-summary')
@login_required
def api_portfolio_summary() -> Response:
    """API endpoint for portfolio summary."""
    svc = get_services()
    portfolio_summary, book_value = svc.overview_service.get_portfolio_summary()

    return jsonify(decimal_json({
        'portfolio_summary': portfolio_summary,
        'book_value': book_value
    }))


@dashboard_bp.route('/api/holdings')
@login_required
def api_holdings() -> Response:
    """API endpoint to get held quantity for a symbol in a portfolio.

    Query Parameters:
        portfolio_id: Portfolio ID
        symbol: Ticker symbol
        date: Optional sale date for an additional quantity limit
    """
    try:
        try:
            portfolio_id = int(request.args.get('portfolio_id') or 0)
        except (ValueError, TypeError):
            return jsonify({'error': MESSAGES['INVALID_PORTFOLIO_ID']}), 400

        if portfolio_id <= 0:
            return jsonify({'error': MESSAGES['INVALID_PORTFOLIO_ID']}), 400

        symbol = PortfolioCalculator.normalize_symbol(request.args.get('symbol', ''))
        if not symbol:
            return jsonify({'error': MESSAGES['INVALID_SYMBOL']}), 400

        svc = get_services()
        portfolio = svc.portfolio_repo.get_by_id(portfolio_id)
        if not portfolio:
            return jsonify({'error': MESSAGES['PORTFOLIO_NOT_FOUND']}), 404

        result = {'portfolio_id': portfolio_id, 'symbol': symbol}
        if 'date' in request.args:
            form = TransactionDateForm(request.args)
            if not form.validate():
                return jsonify({'error': form.errors['date']}), 400
            held_qty, maximum = PortfolioCalculator.get_sale_capacity(
                portfolio_id, symbol, form.get_cleaned_data()['date'],
                user_id=svc.portfolio_repo.user_id,
            )
            result['max_sell_quantity'] = sell_max_text(maximum)
        else:
            held_qty = PortfolioCalculator.get_quantity_held_for_symbol(
                portfolio_id, symbol, user_id=svc.portfolio_repo.user_id,
            )

        held_qty_str = decimal_text(held_qty)

        if '.' in held_qty_str:
            held_qty_str = held_qty_str.rstrip('0').rstrip('.')

        if held_qty_str == '' or held_qty_str == '-0':
            held_qty_str = '0'

        result['held_quantity'] = held_qty_str
        response = jsonify(result)
        response.headers['Cache-Control'] = 'no-store'
        return response

    except Exception:
        # Don't leak the raw exception text to the client — it surfaced
        # SQLAlchemy / Decimal internals on errors and was a stable
        # info-disclosure surface for any logged-in user.
        logger.exception('api_holdings failed')
        return jsonify({'error': MESSAGES['INTERNAL_SERVER_ERROR']}), 500
