
# Customer Churn Retention Agent — Neo4j Schema

## 1. Overview

Neo4j stores customer information, customer segments, contracts, internet services, and retention offers.

The graph database helps the agent identify which retention offers may be suitable for a customer.

## 2. Node Labels and Properties

### Customer
Represents a telecom customer from the Telco Customer Churn dataset.

Properties:
- customerID: Unique customer identifier
- gender
- SeniorCitizen
- Partner
- Dependents
- tenure
- PhoneService
- MultipleLines
- OnlineSecurity
- OnlineBackup
- DeviceProtection
- TechSupport
- StreamingTV
- StreamingMovies
- PaperlessBilling
- PaymentMethod
- MonthlyCharges
- TotalCharges
- Churn

### Segment
Represents a customer category based on retention rules.

Initial segment IDs:
- SEG_LONG_TENURE
- SEG_HIGH_VALUE
- SEG_FIBER
- SEG_NO_SUPPORT
- SEG_MANUAL_PAY
- SEG_MONTH_TO_MONTH

A customer can belong to multiple segments.

### Contract
Represents the customer's contract type.

Properties:
- name

Possible values:
- Month-to-month
- One year
- Two year

### InternetService
Represents the customer's internet service type.

Properties:
- name

Possible values:
- DSL
- Fiber optic
- No

### Offer
Represents an official retention offer.

Properties:
- offer_id: Unique offer identifier
- name
- offer_type
- minimum_tenure
- minimum_monthly_charges
- required_internet_service
- required_tech_support
- required_payment_method
- minimum_risk_level
- discount_percentage
- duration_months
- description

Eligibility conditions are stored as Offer properties (the `requirements` field returned by the tool is built from them) and evaluated in `graph_tool.py` after the graph returns the offers that TARGET the customer's segments.

## 3. Relationships

- (Customer)-[:IN_SEGMENT]->(Segment)
- (Customer)-[:ON_CONTRACT]->(Contract)
- (Customer)-[:USES_INTERNET]->(InternetService)
- (Offer)-[:TARGETS]->(Segment)

### Mapping to the project plan
The plan lists Plan and Eligibility nodes with ON_PLAN, AVAILABLE_FOR and REQUIRES. In this implementation:
- Plan -> `Contract` and `InternetService` nodes (ON_CONTRACT, USES_INTERNET)
- AVAILABLE_FOR -> `(Offer)-[:TARGETS]->(Segment)` joined with `(Customer)-[:IN_SEGMENT]->(Segment)`
- Eligibility / REQUIRES -> Offer properties (`minimum_tenure`, `required_contract`, ...), shown as `requirements`

## 4. Customer Segmentation Rules

- SEG_LONG_TENURE: tenure >= 12 months
- SEG_HIGH_VALUE: tenure >= 24 months AND MonthlyCharges >= 80
- SEG_FIBER: InternetService = Fiber optic
- SEG_NO_SUPPORT: TechSupport = No AND InternetService is DSL or Fiber optic
- SEG_MANUAL_PAY: PaymentMethod is Electronic check or Mailed check
- SEG_MONTH_TO_MONTH: Contract = Month-to-month

Segments may overlap.

## 5. Retention Offer IDs

The graph must contain these six official offers:

- OFF_LOYALTY_15
- OFF_CONTRACT_UPGRADE
- OFF_FIBER_SPEED
- OFF_TECH_SUPPORT_FREE
- OFF_AUTOPAY_CREDIT
- OFF_HIGH_VALUE_RETENTION

Offer eligibility must follow the official retention policy and offer descriptions.

## 6. Important Business Rules

- Low risk: only OFF_FIBER_SPEED and OFF_AUTOPAY_CREDIT.
- Medium risk: eligible offers with minimum risk level Low or Medium.
- High risk: any eligible offer, including high-risk offers.
- A customer must not receive an offer if their unpaid balance is more than 60 days overdue.
- Only one retention offer is allowed within 12 months.
- Two discount offers cannot be combined.
- Missing information must never be assumed.

## 7. Data Limitations

The original dataset does not contain:
- Previous retention offer history
- Unpaid balance or overdue days
- Current active discounts
- Current internet speed tier

These conditions require additional account information before confirming eligibility.

The Churn column represents historical churn status, not the ML model's predicted churn probability.
