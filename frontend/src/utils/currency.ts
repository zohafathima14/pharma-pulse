const inrFormatter = new Intl.NumberFormat('en-IN', {
  style: 'currency',
  currency: 'INR',
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

const quantityFormatter = new Intl.NumberFormat('en-IN', {
  minimumFractionDigits: 0,
  maximumFractionDigits: 3,
});

/**
 * Format a decimal string or number as INR (₹) with Indian digit grouping.
 * Avoids throwing on empty or nullish values.
 */
export function formatInr(value: string | number | null | undefined): string {
  if (value === null || value === undefined || value === '') {
    return '₹0.00';
  }
  const numeric = typeof value === 'number' ? value : Number(value);
  if (!Number.isFinite(numeric)) {
    return '₹0.00';
  }
  return inrFormatter.format(numeric);
}

/**
 * Format inventory quantities cleanly up to 3 decimal places without trailing .000 noise.
 */
export function formatQuantity(value: string | number | null | undefined): string {
  if (value === null || value === undefined || value === '') {
    return '0';
  }
  const numeric = typeof value === 'number' ? value : Number(value);
  if (!Number.isFinite(numeric)) {
    return '0';
  }
  return quantityFormatter.format(numeric);
}
