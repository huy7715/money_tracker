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

const START = '// Helper: Parse string with dots/commas to number';
const END = '// Smart Input Logic: calculate sums, format on blur, revert on focus';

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

// getFullAmount reads from an input-like object
check('getFullAmount expression', getFullAmount({ value: '76+133' }), 209000);
check('getFullAmount plain', getFullAmount({ value: '100' }), 100000);

console.log();
if (failures.length) {
    console.log('FAILED:', failures);
    process.exit(1);
}
console.log('ALL TESTS PASSED');
