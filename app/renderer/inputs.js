// One decimal-integer check shared by both entry screens and both main-process validators.
// Blank means unknown. Invalid input must not silently become an estimate.
'use strict';
(function (root) {
  function bedCount(value) {
    if (value == null || value === '') return null;
    if (typeof value === 'string') {
      const digits = value.trim().replace(/[٠-٩۰-۹]/g, (d) => String(d.charCodeAt(0) & 15));
      if (!/^[0-9]+$/.test(digits)) return undefined;
      value = Number(digits);
    }
    return Number.isSafeInteger(value) && value > 0 ? value : undefined;
  }
  if (typeof module !== 'undefined' && module.exports) module.exports = { bedCount };
  else root.MGInputs = { bedCount };
})(typeof window !== 'undefined' ? window : globalThis);
