export type UserRole = 'ADMIN' | 'MANAGER' | 'STAFF' | 'AUDITOR';

export type Permission =
  | 'dashboard:read'
  | 'medicines:read'
  | 'medicines:write'
  | 'suppliers:read'
  | 'suppliers:write'
  | 'purchases:read'
  | 'purchases:write'
  | 'batches:read'
  | 'batches:block'
  | 'costs:read'
  | 'stock:read'
  | 'stock:adjust'
  | 'sales:read'
  | 'sales:create'
  | 'sales:override_fefo'
  | 'sales:reverse'
  | 'returns:read'
  | 'returns:create'
  | 'returns:approve'
  | 'alerts:read'
  | 'reports:read'
  | 'reports:export'
  | 'imports:execute'
  | 'reconciliation:run'
  | 'audit:read_full'
  | 'audit:read_operational'
  | 'users:manage'
  | 'settings:manage';

export interface UserRead {
  id: string;
  username: string;
  full_name: string;
  role: UserRole;
  is_active: boolean;
  locked_until: string | null;
  created_at: string;
  updated_at: string;
}

export interface LoginRequest {
  username: string;
  password: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: 'bearer';
  expires_in: number;
  csrf_token: string;
  user: UserRead;
}

export interface CurrentUserResponse {
  user: UserRead;
  permissions: Permission[];
}

export interface ChangePasswordRequest {
  current_password: string;
  new_password: string;
}

export interface MessageResponse {
  message: string;
}

export interface FieldError {
  field: string;
  code: string;
  message: string;
}

export interface ErrorResponsePayload {
  code: string;
  message: string;
  field_errors: FieldError[];
  request_id: string;
}

export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface StatusUpdateRequest {
  is_active: boolean;
  reason?: string | null;
}

// --- Medicines ---

export interface MedicineRead {
  id: string;
  medicine_code: string;
  name: string;
  generic_name: string | null;
  brand: string | null;
  manufacturer: string | null;
  category: string | null;
  dosage_form: string | null;
  strength: string | null;
  unit_of_measurement: string;
  barcode: string | null;
  reorder_level: string;
  target_stock: string | null;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface MedicineCreate {
  medicine_code: string;
  name: string;
  generic_name?: string | null;
  brand?: string | null;
  manufacturer?: string | null;
  category?: string | null;
  dosage_form?: string | null;
  strength?: string | null;
  unit_of_measurement: string;
  barcode?: string | null;
  reorder_level?: string;
  target_stock?: string | null;
  is_active?: boolean;
}

export interface MedicineUpdate {
  name?: string;
  generic_name?: string | null;
  brand?: string | null;
  manufacturer?: string | null;
  category?: string | null;
  dosage_form?: string | null;
  strength?: string | null;
  unit_of_measurement?: string;
  barcode?: string | null;
  reorder_level?: string;
  target_stock?: string | null;
  is_active?: boolean;
}

export type MedicineSortField =
  | 'name'
  | 'medicine_code'
  | 'generic_name'
  | 'category'
  | 'manufacturer'
  | 'reorder_level'
  | 'created_at'
  | 'updated_at';

// --- Suppliers ---

export interface SupplierRead {
  id: string;
  name: string;
  contact_person: string | null;
  phone: string | null;
  email: string | null;
  address: string | null;
  gstin: string | null;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface SupplierCreate {
  name: string;
  contact_person?: string | null;
  phone?: string | null;
  email?: string | null;
  address?: string | null;
  gstin?: string | null;
  is_active?: boolean;
}

export interface SupplierUpdate {
  name?: string;
  contact_person?: string | null;
  phone?: string | null;
  email?: string | null;
  address?: string | null;
  gstin?: string | null;
  is_active?: boolean;
}

export type SupplierSortField = 'name' | 'created_at' | 'updated_at';

// --- Dashboard & Monitoring Reports ---

export type BatchStatus = 'ACTIVE' | 'BLOCKED' | 'CLOSED';
export type ExpiryCategory = 'CRITICAL' | 'URGENT' | 'WARNING' | 'UPCOMING' | 'SAFE';
export type StockHealthStatus = 'OUT_OF_STOCK' | 'LOW_STOCK' | 'ADEQUATE';

export interface ExpiryThresholdsRead {
  urgent_days: number;
  warning_days: number;
  upcoming_days: number;
}

export interface DashboardSummaryRead {
  business_date: string;
  thresholds: ExpiryThresholdsRead;
  total_active_medicines: number;
  total_active_batches: number;
  total_sellable_units: string;
  total_quarantined_units: string;
  total_blocked_units: string;
  expired_sellable_units: string;
  expired_batch_count: number;
  expiring_soon_batch_count: number;
  low_stock_medicine_count: number;
  out_of_stock_medicine_count: number;
}

export interface ExpiryAlertItemRead {
  batch_id: string;
  batch_number: string;
  medicine_id: string;
  medicine_code: string;
  medicine_name: string;
  unit_of_measurement: string;
  batch_status: BatchStatus;
  expiry_date: string;
  days_remaining: number;
  expiry_category: ExpiryCategory;
  is_expired: boolean;
  sellable_quantity: string;
  quarantined_quantity: string;
  blocked_quantity: string;
  total_physical_quantity: string;
  available_sellable_quantity: string;
}

export interface ExpiryCategoryCountsRead {
  expired_with_stock_count: number;
  urgent_count: number;
  warning_count: number;
  upcoming_count: number;
  safe_count: number;
  zero_stock_expired_count: number;
}

export interface ExpiryReportResponse {
  business_date: string;
  thresholds: ExpiryThresholdsRead;
  counts: ExpiryCategoryCountsRead;
  expired_stock: ExpiryAlertItemRead[];
  items: ExpiryAlertItemRead[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface LowStockMedicineItemRead {
  medicine_id: string;
  medicine_code: string;
  medicine_name: string;
  category: string | null;
  unit_of_measurement: string;
  is_active: boolean;
  reorder_level: string;
  target_stock: string | null;
  available_sellable_quantity: string;
  quarantined_quantity: string;
  blocked_quantity: string;
  expired_sellable_quantity: string;
  active_sellable_batch_count: number;
  stock_status: StockHealthStatus;
  shortage_quantity: string;
  suggested_reorder_quantity: string | null;
}

export interface LowStockReportResponse {
  business_date: string;
  out_of_stock_count: number;
  low_stock_count: number;
  adequate_count: number;
  items: LowStockMedicineItemRead[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface BucketValuationSummaryRead {
  sellable_valued_quantity: string;
  sellable_receipt_value: string;
  unvalued_sellable_quantity: string;
  quarantined_valued_quantity: string;
  quarantined_provenance_value: string;
  unvalued_quarantined_quantity: string;
  blocked_valued_quantity: string;
  blocked_provenance_value: string;
  unvalued_blocked_quantity: string;
  total_valued_quantity: string;
  total_provenance_value: string;
  total_unvalued_quantity: string;
}

export interface ValuationReceiptLotRead {
  purchase_id: string;
  purchase_reference: string;
  purchase_line_id: string;
  received_at: string | null;
  remaining_quantity: string;
  unit_cost: string;
  line_value: string;
}

export interface BatchValuationItemRead {
  batch_id: string;
  batch_number: string;
  medicine_id: string;
  medicine_code: string;
  medicine_name: string;
  expiry_date: string;
  is_expired: boolean;
  sellable_quantity: string;
  sellable_valued_quantity: string;
  sellable_receipt_value: string;
  unvalued_sellable_quantity: string;
  quarantined_quantity: string;
  quarantined_valued_quantity: string;
  quarantined_provenance_value: string;
  unvalued_quarantined_quantity: string;
  blocked_quantity: string;
  blocked_valued_quantity: string;
  blocked_provenance_value: string;
  unvalued_blocked_quantity: string;
  total_provenance_value: string;
  receipt_lots: ValuationReceiptLotRead[];
}

export interface InventoryValuationReportRead {
  generated_at: string;
  business_date: string;
  valuation_basis: string;
  valuation_disclaimer: string;
  limitations: string[];
  totals: BucketValuationSummaryRead;
  items?: BatchValuationItemRead[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

// --- Inventory & Batches ---

export type InventoryBucket = 'SELLABLE' | 'QUARANTINED' | 'BLOCKED';

export type AdjustmentType =
  | 'DAMAGED'
  | 'EXPIRED'
  | 'MISSING'
  | 'PHYSICAL_COUNT_DISCREPANCY'
  | 'INCORRECT_RECORD'
  | 'APPROVED_CORRECTION';

export type AdjustmentSourceClassification =
  | 'PHYSICAL_COUNT_SURPLUS'
  | 'DATA_ENTRY_CORRECTION'
  | 'UNBILLED_BONUS'
  | 'DAMAGE_WRITE_OFF'
  | 'EXPIRY_WRITE_OFF'
  | 'SHRINKAGE_LOSS'
  | 'RECONCILIATION_REPAIR'
  | 'OTHER';

export interface BatchRead {
  id: string;
  medicine_id: string;
  supplier_id: string | null;
  batch_number: string;
  manufacturing_date: string | null;
  expiry_date: string;
  received_date: string;
  sellable_quantity: string;
  quarantined_quantity: string;
  blocked_quantity: string;
  /** Redacted (omitted) for users without `costs:read` permission (e.g., STAFF). */
  purchase_cost_reference?: string | null;
  selling_price: string | null;
  status: BatchStatus;
  block_reason: string | null;
  created_at: string;
  updated_at: string;
}

export type BatchSortField =
  | 'expiry_date'
  | 'received_date'
  | 'batch_number'
  | 'sellable_quantity'
  | 'created_at';

export interface StockAdjustmentCreate {
  adjustment_reference: string;
  medicine_id: string;
  batch_id: string;
  purchase_line_id?: string | null;
  adjustment_type: AdjustmentType;
  source_classification?: AdjustmentSourceClassification | null;
  inventory_bucket: InventoryBucket;
  target_bucket?: InventoryBucket | null;
  quantity_change: string;
  reason: string;
  reference_note?: string | null;
}

export interface StockAdjustmentRead {
  id: string;
  adjustment_reference: string;
  medicine_id: string;
  batch_id: string;
  purchase_line_id: string | null;
  adjustment_type: AdjustmentType;
  source_classification: AdjustmentSourceClassification | null;
  inventory_bucket: InventoryBucket;
  target_bucket: InventoryBucket | null;
  quantity_change: string;
  quantity: string;
  previous_quantity: string;
  new_quantity: string;
  target_previous_quantity: string | null;
  target_new_quantity: string | null;
  unlinked_lot_quantity_delta: string;
  reason: string;
  reference_note: string | null;
  performed_by: string;
  created_at: string;
}

export type AdjustmentSortField =
  | 'created_at'
  | 'adjustment_reference'
  | 'adjustment_type'
  | 'quantity';

// --- Purchases & Sales ---

export type PurchaseStatus = 'DRAFT' | 'RECEIVED' | 'CANCELLED' | 'REVERSED';
export type SaleStatus = 'DRAFT' | 'POSTED' | 'CANCELLED' | 'REVERSED';
export type DiscountType = 'NONE' | 'FLAT' | 'PERCENTAGE';
export type TaxCalculationMode = 'EXCLUSIVE' | 'INCLUSIVE';

export interface PurchaseLineCreate {
  medicine_id: string;
  batch_number: string;
  manufacturing_date?: string | null;
  expiry_date: string;
  ordered_quantity?: string | null;
  received_quantity?: string | null;
  unit_cost: string;
  gst_rate?: string;
  tax_amount?: string | null;
  tax_mode?: TaxCalculationMode;
  discount_type?: DiscountType;
  discount_value?: string;
}

export interface PurchaseLineUpdate {
  batch_number?: string;
  manufacturing_date?: string | null;
  expiry_date?: string;
  ordered_quantity?: string;
  received_quantity?: string;
  unit_cost?: string;
  gst_rate?: string;
  tax_amount?: string | null;
  tax_mode?: TaxCalculationMode;
  discount_type?: DiscountType;
  discount_value?: string;
}

export interface PurchaseCreate {
  purchase_reference: string;
  supplier_id: string;
  purchase_date: string;
  invoice_reference: string;
  invoice_date?: string | null;
  discount_type?: DiscountType;
  discount_value?: string;
  notes?: string | null;
  lines: PurchaseLineCreate[];
}

export interface PurchaseUpdate {
  purchase_date?: string;
  invoice_reference?: string;
  invoice_date?: string | null;
  discount_type?: DiscountType;
  discount_value?: string;
  notes?: string | null;
}

export interface PurchaseLineRead {
  id: string;
  purchase_id: string;
  medicine_id: string;
  batch_id: string | null;
  batch_number: string;
  manufacturing_date: string | null;
  expiry_date: string;
  ordered_quantity: string;
  received_quantity: string;
  /** Redacted (omitted) for users without `costs:read` permission (e.g., STAFF). */
  unit_cost?: string;
  gst_rate?: string;
  tax_amount?: string;
  discount_type?: DiscountType;
  discount_value?: string;
  discount_amount?: string;
  line_total?: string;
  created_at: string;
}

export interface PurchaseRead {
  id: string;
  purchase_reference: string;
  supplier_id: string;
  supplier_snapshot: Record<string, unknown>;
  purchase_date: string;
  invoice_reference: string;
  invoice_date: string | null;
  status: PurchaseStatus;
  /** Financial summary fields are redacted (omitted) for STAFF. */
  subtotal?: string;
  tax_amount?: string;
  discount_type?: DiscountType;
  discount_value?: string;
  discount_amount?: string;
  total_amount?: string;
  notes: string | null;
  created_by: string;
  received_by: string | null;
  cancelled_by: string | null;
  cancel_reason: string | null;
  created_at: string;
  updated_at: string;
  posted_at: string | null;
  received_at: string | null;
  cancelled_at: string | null;
  lines: PurchaseLineRead[];
}

export type PurchaseSortField =
  | 'purchase_date'
  | 'purchase_reference'
  | 'invoice_reference'
  | 'status'
  | 'total_amount'
  | 'created_at'
  | 'received_at';

export interface BatchOverrideInput {
  batch_id: string;
  reason: string;
}

export interface SaleLineCreate {
  medicine_id: string;
  requested_quantity: string;
  unit_price: string;
  gst_rate?: string;
  tax_amount?: string | null;
  tax_mode?: TaxCalculationMode;
  discount_type?: DiscountType;
  discount_value?: string;
  batch_override?: BatchOverrideInput | null;
}

export interface SaleLineUpdate {
  requested_quantity?: string;
  unit_price?: string;
  gst_rate?: string;
  tax_amount?: string | null;
  tax_mode?: TaxCalculationMode;
  discount_type?: DiscountType;
  discount_value?: string;
  batch_override?: BatchOverrideInput | null;
  clear_batch_override?: boolean;
}

export interface SaleCreate {
  sale_reference: string;
  sale_date?: string | null;
  customer_name?: string | null;
  customer_phone?: string | null;
  customer_reference?: string | null;
  discount_type?: DiscountType;
  discount_value?: string;
  notes?: string | null;
  items: SaleLineCreate[];
}

export interface SaleUpdate {
  sale_date?: string;
  customer_name?: string | null;
  customer_phone?: string | null;
  customer_reference?: string | null;
  discount_type?: DiscountType;
  discount_value?: string;
  notes?: string | null;
}

export interface SaleAllocationRead {
  id: string;
  sale_line_id: string;
  batch_id: string;
  purchase_line_id?: string | null;
  allocated_quantity: string;
  /** Redacted (omitted) for STAFF. */
  unit_cost_reference?: string | null;
  line_cogs?: string;
  fefo_overridden: boolean;
  override_reason: string | null;
  created_at: string;
}

export interface SaleLineRead {
  id: string;
  sale_id: string;
  medicine_id: string;
  requested_quantity: string;
  unit_price: string;
  gst_rate: string;
  tax_mode: TaxCalculationMode;
  is_tax_explicit: boolean;
  tax_amount: string;
  discount_type: DiscountType;
  discount_value: string;
  discount_amount: string;
  line_total: string;
  override_batch_id: string | null;
  override_reason: string | null;
  created_at: string;
  allocations: SaleAllocationRead[];
}

export interface SaleRead {
  id: string;
  sale_reference: string;
  sale_date: string;
  status: SaleStatus;
  customer_name: string | null;
  customer_phone: string | null;
  customer_reference: string | null;
  gross_sales: string;
  subtotal: string;
  revenue_excl_tax: string;
  tax_amount: string;
  discount_type: DiscountType;
  discount_value: string;
  discount_amount: string;
  grand_total: string;
  /** COGS and gross profit are omitted for STAFF. */
  total_cogs?: string;
  gross_profit?: string;
  notes: string | null;
  created_by: string;
  posted_by: string | null;
  cancelled_by: string | null;
  reversed_by: string | null;
  cancel_reason: string | null;
  reversal_reason: string | null;
  created_at: string;
  updated_at: string;
  posted_at: string | null;
  cancelled_at: string | null;
  reversed_at: string | null;
  lines: SaleLineRead[];
}

export interface SalePreviewAllocation {
  batch_id: string;
  batch_number: string;
  expiry_date: string;
  purchase_line_id?: string | null;
  allocated_quantity: string;
  unit_cost?: string;
  line_cogs?: string;
  fefo_overridden: boolean;
  override_reason: string | null;
}

export interface SalePreviewLine {
  sale_line_id: string;
  medicine_id: string;
  requested_quantity: string;
  allocations: SalePreviewAllocation[];
}

export interface SalePreviewResponse {
  sale_id: string;
  sale_reference: string;
  business_date: string;
  gross_sales: string;
  revenue_excl_tax: string;
  tax_amount: string;
  discount_amount: string;
  grand_total: string;
  projected_cogs?: string;
  projected_gross_profit?: string;
  lines: SalePreviewLine[];
}

export interface SaleInvoiceLine {
  sale_line_id: string;
  medicine_id: string;
  medicine_code: string;
  medicine_name: string;
  unit_of_measurement: string;
  quantity: string;
  unit_price: string;
  gst_rate: string;
  tax_mode: TaxCalculationMode;
  tax_amount: string;
  discount_amount: string;
  line_total: string;
  batches: string[];
}

export interface SaleInvoiceRead {
  sale_id: string;
  sale_reference: string;
  sale_date: string;
  status: SaleStatus;
  pharmacy_name: string;
  customer_name: string | null;
  customer_phone: string | null;
  customer_reference: string | null;
  gross_sales: string;
  subtotal: string;
  revenue_excl_tax: string;
  tax_amount: string;
  discount_amount: string;
  grand_total: string;
  total_cogs?: string;
  gross_profit?: string;
  posted_at: string | null;
  lines: SaleInvoiceLine[];
}

export type SaleSortField =
  | 'sale_date'
  | 'sale_reference'
  | 'status'
  | 'grand_total'
  | 'created_at'
  | 'posted_at';

// --- Customer Returns, Quarantine Inspection & Supplier Returns ---

export type ReturnApprovalStatus =
  | 'PENDING_INSPECTION'
  | 'PARTIALLY_APPROVED'
  | 'APPROVED_RESTOCK'
  | 'APPROVED_DISPOSAL'
  | 'REJECTED';

export type ReturnCondition =
  | 'SEALED_GOOD'
  | 'UNOPENED_INTACT'
  | 'OPENED'
  | 'DAMAGED'
  | 'EXPIRED'
  | 'UNKNOWN'
  | 'OTHER';

export type ReturnLineStatus =
  | 'PENDING_INSPECTION'
  | 'PARTIALLY_INSPECTED'
  | 'APPROVED_RESTOCK'
  | 'APPROVED_DAMAGED'
  | 'APPROVED_DISPOSAL'
  | 'MIXED_INSPECTION';

export type ReturnInspectionClassification =
  | 'QUARANTINED'
  | 'APPROVED_FOR_RESALE'
  | 'DAMAGED'
  | 'DISPOSED';

export type SupplierReturnStatus = 'POSTED';

export interface SaleReturnLineCreate {
  original_sale_line_id?: string | null;
  batch_id: string;
  returned_quantity: string;
  return_condition: ReturnCondition;
}

export interface SaleReturnCreate {
  return_reference: string;
  original_sale_id?: string | null;
  return_date?: string | null;
  return_reason: string;
  lines: SaleReturnLineCreate[];
}

export interface ReturnInspectionLineDecision {
  sale_return_line_id: string;
  classification: ReturnInspectionClassification;
  quantity?: string | null;
  reason?: string | null;
}

export interface ReturnInspectionCreate {
  reason: string;
  lines: ReturnInspectionLineDecision[];
}

export interface SaleReturnLineRead {
  id: string;
  sale_return_id: string;
  original_sale_line_id: string | null;
  batch_id: string;
  returned_quantity: string;
  quarantined_quantity: string;
  approved_quantity: string;
  damaged_quantity: string;
  disposed_quantity: string;
  return_condition: ReturnCondition;
  inspection_status: ReturnLineStatus;
  decision_reason: string | null;
  refund_subtotal: string;
  refund_tax: string;
  refund_total: string;
  /** Redacted (omitted) for STAFF. */
  cogs_reversed?: string;
  created_at: string;
  updated_at: string;
}

export interface SaleReturnRead {
  id: string;
  return_reference: string;
  original_sale_id: string | null;
  return_reason: string;
  approval_status: ReturnApprovalStatus;
  return_date: string;
  refund_subtotal: string;
  refund_tax: string;
  refund_total: string;
  /** Redacted (omitted) for STAFF. */
  total_cogs_reversed?: string;
  processed_by: string;
  approved_by: string | null;
  approved_at: string | null;
  created_at: string;
  updated_at: string;
  lines: SaleReturnLineRead[];
}

export interface ReturnInspectionRecordRead {
  id: string;
  sale_return_id: string;
  sale_return_line_id: string;
  batch_id: string;
  classification: ReturnInspectionClassification;
  quantity: string;
  reason: string;
  inspected_by: string;
  inspected_at: string;
}

export interface ReturnInspectionSummaryRead {
  sale_return: SaleReturnRead;
  inspections: ReturnInspectionRecordRead[];
}

export type SaleReturnSortField =
  | 'return_date'
  | 'return_reference'
  | 'approval_status'
  | 'created_at';

export interface SupplierReturnLineCreate {
  purchase_line_id: string;
  returned_quantity: string;
}

export interface SupplierReturnCreate {
  return_reference: string;
  return_date?: string | null;
  return_reason: string;
  lines: SupplierReturnLineCreate[];
}

export interface SupplierReturnLineRead {
  id: string;
  supplier_return_id: string;
  purchase_line_id: string;
  medicine_id: string;
  batch_id: string;
  returned_quantity: string;
  /** Cost and monetary fields omitted for STAFF. */
  unit_cost?: string;
  tax_amount?: string;
  discount_amount?: string;
  line_total?: string;
  created_at: string;
}

export interface SupplierReturnRead {
  id: string;
  return_reference: string;
  purchase_id: string;
  supplier_id: string;
  return_date: string;
  return_reason: string;
  status: SupplierReturnStatus;
  /** Cost and monetary fields omitted for STAFF. */
  subtotal_amount?: string;
  tax_amount?: string;
  discount_amount?: string;
  total_return_value?: string;
  created_by: string;
  created_at: string;
  lines: SupplierReturnLineRead[];
}

export type SupplierReturnSortField =
  | 'return_date'
  | 'return_reference'
  | 'created_at';

// --- Stock Movements, Reconciliation, Users & Audit Logs ---

export type LedgerTransactionType =
  | 'PURCHASE_RECEIPT'
  | 'SALE'
  | 'SALE_REVERSAL'
  | 'RETURN_TO_QUARANTINE'
  | 'RETURN_RESTOCK'
  | 'RETURN_DISPOSAL'
  | 'SUPPLIER_RETURN'
  | 'BATCH_BLOCK'
  | 'BATCH_UNBLOCK'
  | 'ADJUSTMENT'
  | 'DAMAGE'
  | 'WRITE_OFF';

export type LedgerReferenceType =
  | 'PURCHASE'
  | 'SALE'
  | 'SALE_RETURN'
  | 'SUPPLIER_RETURN'
  | 'ADJUSTMENT'
  | 'BATCH_ACTION';

export interface StockMovementItemRead {
  ledger_id: string;
  timestamp: string;
  medicine_id: string;
  medicine_code: string;
  medicine_name: string;
  batch_id: string;
  batch_number: string;
  movement_type: LedgerTransactionType;
  inventory_bucket: InventoryBucket;
  source_bucket: InventoryBucket | null;
  destination_bucket: InventoryBucket | null;
  quantity_change: string;
  quantity: string;
  balance_after: string | null;
  reference_type: LedgerReferenceType;
  reference_id: string;
  reference_document: string | null;
  actor_user_id: string | null;
  actor_username: string | null;
  reason: string | null;
}

export interface StockMovementReportResponse {
  items: StockMovementItemRead[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface ReconciliationDiscrepancyRead {
  code: string;
  severity: 'CRITICAL' | 'WARNING';
  batch_id: string | null;
  batch_number: string | null;
  medicine_id: string | null;
  purchase_line_id: string | null;
  reference_type: string | null;
  reference_id: string | null;
  message: string;
  expected_value: string | null;
  actual_value: string | null;
}

export interface BatchReconciliationRead {
  batch_id: string;
  medicine_id: string;
  batch_number: string;
  stored_sellable_quantity: string;
  stored_quarantined_quantity: string;
  stored_blocked_quantity: string;
  ledger_sellable_quantity: string;
  ledger_quarantined_quantity: string;
  ledger_blocked_quantity: string;
  receipt_remaining_quantity: string;
  unlinked_sellable_adjustments: string;
  expected_receipt_remaining_quantity: string;
  /** Receipt valuation omitted for MANAGER operational view. */
  receipt_value_remaining?: string;
  ledger_entry_count: number;
  is_consistent: boolean;
  discrepancies: ReconciliationDiscrepancyRead[];
}

export interface InventoryReconciliationReportRead {
  generated_at: string;
  business_date: string;
  status: 'CONSISTENT' | 'DISCREPANCY_DETECTED';
  total_batches_checked: number;
  discrepancy_count: number;
  /** Total valuation omitted for MANAGER operational view. */
  total_receipt_value_remaining?: string;
  batches: BatchReconciliationRead[];
  discrepancies: ReconciliationDiscrepancyRead[];
}

export interface UserCreate {
  username: string;
  full_name: string;
  password: string;
  role: UserRole;
  is_active?: boolean;
}

export interface UserUpdate {
  full_name?: string;
  role?: UserRole;
  is_active?: boolean;
}

export interface SessionRevocationResponse {
  user_id: string;
  revoked_count: number;
  message: string;
}

export interface AuditEventRead {
  id: string;
  actor_user_id: string | null;
  actor_role: string | null;
  action: string;
  entity_type: string;
  entity_id: string | null;
  before_json: Record<string, unknown> | null;
  after_json: Record<string, unknown> | null;
  reason: string | null;
  request_id: string;
  ip_address: string | null;
  created_at: string;
}




