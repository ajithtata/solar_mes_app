# Tata Power Solar MES table inventory and ER diagram

```mermaid
erDiagram
  COMPANIES ||--o{ FACTORIES : owns
  FACTORIES ||--o{ DEPARTMENTS : contains
  DEPARTMENTS ||--o{ EMPLOYEES : staffs
  EMPLOYEES ||--o| USERS : account
  USERS }o--o{ ROLES : assigned
  ROLES }o--o{ PERMISSIONS : grants
  USERS }o--o{ FACTORIES : authorized
  FACTORIES ||--o{ PROCESSES : configures
  ITEMS ||--o{ MANUFACTURING_ROUTES : product
  MANUFACTURING_ROUTES ||--o{ ROUTE_STEPS : sequences
  PROCESSES ||--o{ ROUTE_STEPS : performs
  ITEMS ||--o{ JOB_ORDERS : plans
  MANUFACTURING_ROUTES ||--o{ JOB_ORDERS : governs
  JOB_ORDERS ||--o{ LOTS : groups
  LOTS ||--o{ LOT_MOVEMENTS : moves
  LOTS ||--o{ OPERATIONS : executes
  PROCESSES ||--o{ OPERATIONS : records
  LOTS ||--o{ INSPECTION_RESULTS : inspects
  LOTS ||--o{ NONCONFORMANCES : flags
  LOTS ||--o{ REWORK_TRANSACTIONS : reworks
  ITEMS ||--o{ MATERIAL_BATCHES : batches
  LOTS ||--o{ MATERIAL_CONSUMPTIONS : consumes
  MATERIAL_BATCHES ||--o{ MATERIAL_CONSUMPTIONS : supplies
  LOTS ||--o{ MODULE_SERIALS : produces
  MODULE_SERIALS ||--o{ GENEALOGY_LINKS : traces
```

## Tables

Administration/security: `companies`, `factories`, `departments`, `employees`, `users`, `roles`, `permissions`, `user_roles`, `role_permissions`, `user_factories`, `audit_logs`.

Master data: `item_categories`, `item_subcategories`, `items`, `processes`, `production_lines`, `shifts`, `equipment`, `manufacturing_routes`, `route_steps`, `boms`, `bom_lines`, `product_specs`, `defects`, `inspection_templates`.

Production/quality/traceability: `job_orders`, `lots`, `lot_movements`, `operations`, `inspection_results`, `nonconformances`, `rework_transactions`, `material_batches`, `material_consumptions`, `module_serials`, `cell_identities`, `genealogy_links`.

Tables inherit UUID primary keys, UTC timestamps and active flags unless they are association tables or immutable detail rows. Factory scope is carried by factory-owned master and production records. BOM and product specification revisions are explicit. Manufacturing routes have revision and approval fields.
