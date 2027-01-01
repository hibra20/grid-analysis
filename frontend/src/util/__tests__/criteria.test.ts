import test from 'node:test';
import assert from 'node:assert/strict';

import { overridesOf, type CriteriaProfile } from '../../config/criteria.ts';

const defaults = { warning: 80, overload: 100, clear: 110, severe: 120, voltageLower: 0.9, voltageUpper: 1.1, voltageMargin: 0.01, thermalReservePp: 5, aggravationPp: 0.1 };

test('criteria: only the values that differ from the defaults become overrides', () => {
  const profile: CriteriaProfile = {
    active: 2, units: {}, defaults, versions: [],
    current: { version: 2, name: 'Winter', created_at: null, rules_version: '1', values: { ...defaults, overload: 105, aggravationPp: 3 } },
  };
  assert.deepEqual(overridesOf(profile), { overload: 105, aggravationPp: 3 });
});
