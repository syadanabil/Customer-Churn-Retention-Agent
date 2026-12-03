---
doc_type: retention_policy
title: Horizon Telecom Customer Retention Policy
version: 1.0
---

# Horizon Telecom Customer Retention Policy

## Purpose and scope

This policy explains how Horizon Telecom support agents respond when a customer says they want to cancel, downgrade, or move to a competitor. It applies to all residential customers on phone, DSL, and fiber optic internet plans. Business accounts follow a separate policy and are out of scope.

The goal of retention is to keep customers who are a good fit for our services by solving the real reason they want to leave. A retention offer is a tool for solving that problem, not a reward for threatening to cancel. Agents must never pressure a customer, hide the cancellation option, or make promises that are not described in our official offer descriptions.

## Churn risk levels

Every retention conversation starts with the customer's churn risk, which comes from our churn prediction model. The model returns a probability between 0 and 1 that the customer will leave.

- Low risk: probability below 0.4. The customer is unlikely to leave. Focus on answering their question and resolving the issue. Only low-risk offers may be suggested (OFF_FIBER_SPEED, OFF_AUTOPAY_CREDIT).
- Medium risk: probability from 0.4 up to but not including 0.7. The customer may leave. Agents may offer any offer whose minimum churn risk is low or medium, if the customer meets its other requirements.
- High risk: probability of 0.7 or above. The customer is likely to leave. Agents may offer any eligible offer, including the High-Value Retention Package (OFF_HIGH_VALUE_RETENTION) for customers who qualify.

The churn risk must come from the prediction model. Agents must not guess a customer's risk level.

## Retention conversation steps

1. Acknowledge the customer's request and ask for the main reason they want to leave (price, service quality, technical problems, moving, or competitor offer).
2. Check the customer's churn risk using the prediction model.
3. Check which offers the customer is eligible for, based on contract type, tenure, internet service, payment method, monthly charges, and churn risk.
4. Choose the offer that best matches the reason for leaving. For example, a price complaint fits a discount or contract offer, and a technical complaint fits a service offer.
5. Confirm the offer terms in the official offer description before presenting it.
6. Present the offer using an approved message template, personalized with the customer's details.
7. If the customer still wants to cancel, process the cancellation politely. Never refuse or delay a cancellation.

## Limits on retention offers

- A customer may receive at most one retention offer in any 12-month period. If the customer accepted a retention offer in the last 12 months, they are not eligible for another one, but agents may still help with technical or billing issues.
- A customer may combine at most one discount-type offer (OFF_LOYALTY_15, OFF_CONTRACT_UPGRADE, OFF_HIGH_VALUE_RETENTION) with one service or billing offer (OFF_FIBER_SPEED, OFF_TECH_SUPPORT_FREE, OFF_AUTOPAY_CREDIT). Two discount-type offers can never be combined.
- Customers with an unpaid balance more than 60 days overdue are not eligible for any retention offer until the balance is paid.
- Offers may not be extended, increased, or changed by an agent. Only the terms in the official offer descriptions apply.

## When information is missing

If the agent does not have enough information to check churn risk or eligibility (for example, the contract type or tenure is unknown), the agent must ask the customer or look up the account. Agents must never assume values. Presenting an offer the customer is not eligible for creates billing disputes and is treated as a policy violation.

## Escalation

Escalate to a retention supervisor when:
- the customer is high risk and has monthly charges of 80 dollars or more but does not qualify for any offer,
- the customer reports a service outage longer than 48 hours in the last month,
- the customer threatens legal action or files a formal complaint.

Supervisors may approve one-time bill credits of up to 30 dollars for service failures. These credits are not retention offers and do not count toward the 12-month limit.
