/* Browser-side formatting for the landing page demo. */
(function (global) {
  'use strict';

  var moneyFormatter = new Intl.NumberFormat('en-US', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2
  });

  function finite(value) {
    var number = Number(value);
    if (!Number.isFinite(number) || number === 0) return 0;
    return number;
  }

  function money(value, signed) {
    var number = finite(value);
    return (signed && number > 0 ? '+' : '') + moneyFormatter.format(number);
  }

  function percentage(value, digits, signed) {
    var number = finite(value);
    var precision = Number.isInteger(digits) ? digits : 2;
    return (signed && number > 0 ? '+' : '') + number.toFixed(precision) + '%';
  }

  global.OnePortfolioDisplay = Object.freeze({
    money: money,
    percentage: percentage
  });
}(window));
