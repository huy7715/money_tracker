/**
 * Checks for the "smart amount" calculator used by the add/edit transaction form.
 *
 * The evaluator source is extracted straight from web/static/js/script.js so the
 * test always exercises the real code instead of a copy. Usage:
 *     node tests/test_amount_expression.js
 */
const fs = require('fs');
const path = require('path');

const scriptPath = path.join(__dirname, '..', 'web', 'static', 'js', 'script.js');
const source = fs.readFileSync(scriptPath, 'utf8');

const START = '// Helper: Parse string with dots/commas and Vietnamese currency shorthands to number';
const END = '// Smart Input Logic: calculate sums, live preview for all shorthands, format on blur, safe revert on focus';

const startIndex = source.indexOf(START);
const endIndex = source.indexOf(END, startIndex);
if (startIndex === -1 || endIndex === -1) {
    console.error('Could not locate the amount helpers inside script.js');
    process.exit(1);
}

const helpers = source.slice(startIndex, endIndex);

const build = new Function(`
    const WHITESPACE_REGEX = /\\s+/g;
    const DOT_REGEX = /\\./g;
    const COMMA_REGEX = /,/g;
    ${helpers}
    return { parseVND, parseAmountTerm, evaluateAmountExpression, formatVND, getFullAmount };
`);

const api = build();
const evaluate = api.evaluateAmountExpression;
const getFullAmount = api.getFullAmount;

const failures = [];

function check(label, actual, expected) {
    const ok = Object.is(actual, expected);
    console.log((ok ? 'PASS  ' : 'FAIL  ') + label + (ok ? '' : ` | got ${actual} expected ${expected}`));
    if (!ok) failures.push(label);
}

// Single values keep the legacy "plain number = nghìn" behaviour
check('single 100 -> 100.000', evaluate('100'), 100000);
check('single 5000 -> 5.000.000', evaluate('5000'), 5000000);
check('dotted 100.000 preserved', evaluate('100.000'), 100000);
check('suffix 76k', evaluate('76k'), 76000);
check('suffix 1,5tr', evaluate('1,5tr'), 1500000);

// Sums (the requested feature)
check('76+133', evaluate('76+133'), 209000);
check('76+133+45', evaluate('76+133+45'), 254000);
check('76 + 133 (spaces)', evaluate('76 + 133'), 209000);
check('1.000.000+500.000', evaluate('1.000.000+500.000'), 1500000);
check('1,5tr + 200k', evaluate('1,5tr + 200k'), 1700000);

// Subtraction and multiplication / division
check('100-30', evaluate('100-30'), 70000);
check('100*3', evaluate('100*3'), 300000);
check('200k*3 (raw factor)', evaluate('200k*3'), 600000);
check('1.000.000/2 (raw factor)', evaluate('1.000.000/2'), 500000);
check('10x5', evaluate('10x5'), 50000);

// Edge cases
check('empty -> 0', evaluate(''), 0);
check('null -> 0', evaluate(null), 0);
check('trailing operator 76+', evaluate('76+'), 76000);
check('garbage -> 0', evaluate('abc'), 0);

// Vietnamese infix & compound shorthands
check('infix 1tr5 -> 1.500.000', evaluate('1tr5'), 1500000);
check('infix 1tr25 -> 1.250.000', evaluate('1tr25'), 1250000);
check('infix 1tr05 -> 1.050.000', evaluate('1tr05'), 1050000);
check('infix 1tr500 -> 1.500.000', evaluate('1tr500'), 1500000);
check('infix 1tr005 -> 1.005.000', evaluate('1tr005'), 1005000);
check('compound 1tr200k -> 1.200.000', evaluate('1tr200k'), 1200000);
check('compound 1tr50k -> 1.050.000', evaluate('1tr50k'), 1050000);
check('compound 1tr50k5 -> 1.050.500', evaluate('1tr50k5'), 1050500);
check('spaced 1 tr 5 -> 1.500.000', evaluate('1 tr 5'), 1500000);
check('decimal dot 1.5tr -> 1.500.000', evaluate('1.5tr'), 1500000);
check('decimal dot 2.5k -> 2.500', evaluate('2.5k'), 2500);
check('thousands dot 1.500k -> 1.500.000', evaluate('1.500k'), 1500000);
check('unit 1k -> 1.000', evaluate('1k'), 1000);
check('infix 1k5 -> 1.500', evaluate('1k5'), 1500);
check('infix 50k5 -> 50.500', evaluate('50k5'), 50500);
check('infix 15k500 -> 15.500', evaluate('15k500'), 15500);
check('billion 1ty5 -> 1.500.000.000', evaluate('1ty5'), 1500000000);
check('billion 1tỷ200tr -> 1.200.000.000', evaluate('1tỷ200tr'), 1200000000);
check('colloquial 1cu5 -> 1.500.000', evaluate('1cu5'), 1500000);
check('colloquial 1củ5 -> 1.500.000', evaluate('1củ5'), 1500000);
check('colloquial 2lit5 -> 250.000', evaluate('2lit5'), 250000);
check('colloquial 2xị5 -> 250.000', evaluate('2xị5'), 250000);
check('formatted asset balance', evaluate('1.500.000đ'), 1500000);
check('exact VND 500đ -> 500', evaluate('500đ'), 500);
check('exact VND 1500d -> 1.500', evaluate('1500d'), 1500);
check('exact VND 500vnd -> 500', evaluate('500vnd'), 500);
check('compound expr 1tr5 + 50k5 -> 1.550.500', evaluate('1tr5 + 50k5'), 1550500);
check('compound expr 2tr - 350k -> 1.650.000', evaluate('2tr - 350k'), 1650000);
check('compound expr 1tr2 * 2 -> 2.400.000', evaluate('1tr2 * 2'), 2400000);
check('parentheses (50k + 25k) * 2 -> 150.000', evaluate('(50k + 25k) * 2'), 150000);

// getFullAmount reads from an input-like object
check('getFullAmount expression', getFullAmount({ value: '76+133' }), 209000);
check('getFullAmount plain', getFullAmount({ value: '100' }), 100000);
check('getFullAmount 1tr5', getFullAmount({ value: '1tr5' }), 1500000);

console.log();
if (failures.length) {
    console.log('FAILED:', failures);
    process.exit(1);
}
console.log('ALL TESTS PASSED');
