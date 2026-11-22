import { createContext, useContext } from 'react';
import type { ValidationReport } from '../util/loadError';

export interface DataValidationState {
  report: ValidationReport | null;
  failedAttempt: ValidationReport | null;
  pending: boolean;
  error: string;
  canDisplay: boolean;
  refresh: () => void;
  rememberFailure: (report: ValidationReport) => void;
}

export const DataValidationContext = createContext<DataValidationState>({
  report: null, failedAttempt: null, pending: true, error: '', canDisplay: false,
  refresh: () => {}, rememberFailure: () => {},
});
export const useDataValidation = () => useContext(DataValidationContext);
