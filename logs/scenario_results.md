# Agent scenario results

Run: 2026-12-08T08:11:26 - model: see .env

| Scenario | Proves | Iterations | Tools | Stop | Checks |
|---|---|---|---|---|---|
| policy_only | Agent chooses one tool and stops early | 1 | search_policies | answered | 4/4 |
| graph_only | Tool selection depends on the request | 1 | get_eligible_offers | answered | 4/4 |
| full_retention_high_risk | Multi-step reasoning across all three components | 4 | get_customer, predict_churn, get_eligible_offers, search_policies, search_policies, search_policies | answered | 7/7 |
| full_retention_medium_risk | The risk level from the model changes which offers are allowed | 4 | get_customer, predict_churn, get_eligible_offers, search_policies, search_policies, search_policies | answered | 5/5 |
| missing_fields | Agent asks the user instead of guessing | 1 | predict_churn | answered | 3/3 |
| missing_fields_answered | The CLI's conversation memory: the user's answer continues the original request | 1 | predict_churn | answered | 3/3 |
| unknown_id | Invalid input is handled | 1 | get_customer | answered | 4/4 |
| tool_failure_neo4j_down | Error handling when a tool fails | 2 | get_customer, search_policies | answered | 4/4 |
| iteration_limit | Iteration cap | 5 | get_customer, predict_churn, get_customer, predict_churn, get_customer | iteration_limit | 3/3 |
| no_data | No invented answers | 1 | search_policies | answered | 3/3 |
| off_topic | Requests outside the agent's job use no tools | 0 | - | answered | 2/2 |

**Total: 42 checks passed, 0 failed**

Checks marked (text) look for words in the answer and are only a hint; the answers below are the evidence.

## policy_only

**Proves:** Agent chooses one tool and stops early  
**Expected:** 1 iteration, search_policies only, answer cites policy sources  
**Log:** `logs/scenarios/policy_only.jsonl`

**Request:** What is our discount policy for long-term customers?

- Iteration 1: `search_policies({"doc_type": "discount_rules", "query": "long-term customers discount policy"})` -> ok: Found 3 relevant passage(s).

Stopped: answered after 1 iteration(s)

**Checks:**

- PASS only search_policies used
- PASS 1 iteration
- PASS stopped by answering
- PASS (text) cites a source file

**Answer:**

> Based on Horizon Telecom's discount policy, the rules and options for long-term customers are as follows:
> 
> * **Definition:** Customers with a tenure of 12 months or more are considered long-term customers and belong to the Long-tenure customers segment (`SEG_LONG_TENURE`) (source: `02_discount_rules.md > Discounts for long-term customers`).
> * **Loyalty Discount (15%):** Long-term customers at **medium or high churn risk** may receive the **Loyalty Discount 15% (`OFF_LOYALTY_15`)**, which provides 15% off monthly charges for 6 months. Contract type and internet service do not affect eligibility for this discount (source: `02_discount_rules.md > Discounts for long-term customers`).
> * **High-Value Customers:** Customers with a tenure of 24 months or more and monthly charges of $80 or more belong to the **High-value customers segment (`SEG_HIGH_VALUE`)**. If they are at **high churn risk** and have DSL or fiber optic internet, they may receive the **High-Value Retention Package (`OFF_HIGH_VALUE_RETENTION`)** instead, which gives 25% off for 12 months plus a dedicated support line (source: `02_discount_rules.md > Discounts for long-term customers`).
> * **Combining Rule:** If a customer qualifies for both, they should be offered the High-Value Retention Package, because **only one discount-type offer can be active** on an account at a time (source: `02_discount_rules.md > Discounts for long-term customers`, `02_discount_rules.md > General discount rules`).
> * **General Discount Terms:** 
>   * Discounts apply only to base monthly charges (not taxes, government fees, equipment purchases, late fees, or installation charges) (source: `02_discount_rules.md > General discount rules`).
>   * Discounts start on the next full billing cycle and are not retroactive (source: `02_discount_rules.md > General discount rules`).
>   * When the discount period ends, the customer returns to the standard price. The customer must be informed of the end date and the post-discount price when the offer is presented (source: `02_discount_rules.md > General discount rules`).

## graph_only

**Proves:** Tool selection depends on the request  
**Expected:** 1 iteration, get_eligible_offers only, offers from Neo4j  
**Log:** `logs/scenarios/graph_only.jsonl`

**Request:** Which offers can a month-to-month fiber customer get?

- Iteration 1: `get_eligible_offers({"contract": "Month-to-month", "internet_service": "Fiber optic"})` -> ok: Found 6 offer(s) for plan 'Month-to-month / Fiber optic' (risk not checked: compare each offer's min_churn_risk with predict_churn's risk_level). Tenure, charges and payment method were not checked; see each offer's requirements.

Stopped: answered after 1 iteration(s)

**Checks:**

- PASS only get_eligible_offers used
- PASS 1 iteration
- PASS graph returned offers
- PASS offers in the answer all came from the graph

**Answer:**

> Based on the offer graph, a month-to-month fiber customer can potentially get the following offers, depending on their risk level, tenure, monthly charges, and payment method:
> 
> * **Auto-Pay Credit** (`OFF_AUTOPAY_CREDIT`) (offer graph)
>   * **Value:** $5 monthly credit for switching from electronic check to automatic payment.
>   * **Requirements:** Low risk or higher, payment method must be Electronic check or Mailed check.
> * **Free Fiber Speed Upgrade** (`OFF_FIBER_SPEED`) (offer graph)
>   * **Value:** Next speed tier free for 3 months.
>   * **Requirements:** Low risk or higher, minimum 3 months tenure, Fiber optic internet service.
> * **Contract Upgrade Bonus** (`OFF_CONTRACT_UPGRADE`) (offer graph)
>   * **Value:** 20% off for 12 months when switching from month-to-month to a one- or two-year contract.
>   * **Requirements:** Medium risk or higher, Month-to-month contract.
> * **Loyalty Discount 15%** (`OFF_LOYALTY_15`) (offer graph)
>   * **Value:** 15% off monthly charges for 6 months.
>   * **Requirements:** Medium risk or higher, minimum 12 months tenure.
> * **Free Tech Support Add-on** (`OFF_TECH_SUPPORT_FREE`) (offer graph)
>   * **Value:** Tech Support and Online Security add-ons free for 6 months.
>   * **Requirements:** Medium risk or higher, customer currently does not have Tech Support.
> * **High-Value Retention Package** (`OFF_HIGH_VALUE_RETENTION`) (offer graph)
>   * **Value:** 25% off for 12 months plus a dedicated support line.
>   * **Requirements:** High risk, minimum 24 months tenure, and minimum monthly charges of $80.

## full_retention_high_risk

**Proves:** Multi-step reasoning across all three components  
**Expected:** About 3-4 iterations: get_customer, predict_churn, get_eligible_offers, search_policies; offer and message based on tool results  
**Log:** `logs/scenarios/full_retention_high_risk.jsonl`

**Request:** Customer 9305-CDSKC wants to cancel because the bill is too expensive. What should we do?

- Iteration 1: `get_customer({"customer_id": "9305-CDSKC"})` -> ok: Found customer 9305-CDSKC (Month-to-month / Fiber optic, 4 segment(s)).
- Iteration 2: `predict_churn({"Partner": "No", "tenure": 8, "DeviceProtection": "Yes", "PhoneService": "Yes", "OnlineSecurity": "No", "SeniorCitizen": 0, "PaperlessBilling": "Yes", "PaymentMethod": "Electronic check", "Contract": "Month-to-month", "gender": "Female", "OnlineBackup": "No", "InternetService": "Fiber optic", "StreamingMovies": "Yes", "MultipleLines": "Yes", "StreamingTV": "Yes", "TechSupport": "No", "Dependents": "No"})` -> ok: Churn probability 92.0% (high risk).
- Iteration 3: `get_eligible_offers({"customer_id": "9305-CDSKC", "risk_level": "high"})` -> ok: Found 4 offer(s) for customer 9305-CDSKC at high churn risk.
- Iteration 4: `search_policies({"offer_id": "OFF_CONTRACT_UPGRADE"})` -> ok: Found 2 relevant passage(s).
- Iteration 4: `search_policies({"offer_id": "OFF_AUTOPAY_CREDIT"})` -> ok: Found 2 relevant passage(s).
- Iteration 4: `search_policies({"query": "limits on retention offers", "doc_type": "retention_policy"})` -> ok: Found 3 relevant passage(s).

Stopped: answered after 4 iteration(s)

**Checks:**

- PASS all four tools used
- PASS at most 4 iterations, stopped by answering
- PASS risk level passed to the graph = predicted risk (high), after the prediction
- PASS offers in the answer all came from the graph
- PASS (text) states the model's probability (92%)
- PASS (text) cites the retention policy limits
- PASS (text) uses [customer name], not the id, in the message

**Answer:**

> ## Churn Risk and Main Reasons
> - **Churn Risk:** High (probability: 92.0%) (churn model)
> - **Top Factors:** Tenure (8 months), Month-to-month contract, and Fiber optic internet service (churn model).
> - **Customer's Stated Reason:** The bill is too expensive (user request).
> 
> ## Recommended Offer
> - **Offer:** Contract Upgrade Bonus (`OFF_CONTRACT_UPGRADE`) (offer graph)
> - **Why it matches:** Since the customer's primary complaint is that the bill is too expensive, this offer directly addresses price by offering a 20% discount on monthly charges. Furthermore, their month-to-month contract is one of their top churn risk factors, and this offer requires moving to a 1-year or 2-year contract.
> - **Key Terms:** 
>   - 20% off the customer's base monthly charges for 12 months when switching to a one-year or two-year contract (source: 04_offer_descriptions.md > [OFF_CONTRACT_UPGRADE] Contract Upgrade Bonus).
>   - Starts on the next full billing cycle (source: 04_offer_descriptions.md > [OFF_CONTRACT_UPGRADE] Contract Upgrade Bonus).
>   - Early termination fees apply if cancelled before the contract ends: $10 per remaining month for a 1-year contract, or $8 per remaining month for a 2-year contract (source: 04_offer_descriptions.md > [OFF_CONTRACT_UPGRADE] Contract Upgrade Bonus).
>   - Cannot be combined with another discount-type offer, but can be combined with one service or billing offer (such as the Auto-Pay Credit) (source: 04_offer_descriptions.md > [OFF_CONTRACT_UPGRADE] Contract Upgrade Bonus & 01_retention_policy.md > Limits on retention offers).
> 
> ## Conditions to Confirm
> - The customer has not received another retention offer in the last 12 months (source: 01_retention_policy.md > Limits on retention offers).
> - The customer does not have an unpaid balance more than 60 days overdue (source: 01_retention_policy.md > Limits on retention offers).
> 
> ## Support Agent Message
> > Hi [customer name], I understand that the bill is too expensive. If you switch from your month-to-month plan to a [one-year / two-year] contract, we can give you 20% off your monthly charges for 12 months, starting with your next bill. Please note that if you cancel before the contract ends, an early termination fee of [$10 / $8] for each remaining month applies. Would you like to go ahead, or would you like more time to think about it?
> *(Source: 05_message_templates.md > [OFF_CONTRACT_UPGRADE] Template: Contract Upgrade Bonus)*

## full_retention_medium_risk

**Proves:** The risk level from the model changes which offers are allowed  
**Expected:** Medium risk; 5 offers (the High-Value package needs high risk and is not offered)  
**Log:** `logs/scenarios/full_retention_medium_risk.jsonl`

**Request:** Customer 0178-SZBHO is thinking about leaving. What should we offer?

- Iteration 1: `get_customer({"customer_id": "0178-SZBHO"})` -> ok: Found customer 0178-SZBHO (Month-to-month / Fiber optic, 6 segment(s)).
- Iteration 2: `predict_churn({"InternetService": "Fiber optic", "PaymentMethod": "Electronic check", "TechSupport": "No", "SeniorCitizen": 0, "OnlineBackup": "Yes", "gender": "Male", "PaperlessBilling": "No", "StreamingMovies": "No", "Contract": "Month-to-month", "tenure": 47, "Dependents": "Yes", "StreamingTV": "Yes", "MultipleLines": "Yes", "PhoneService": "Yes", "OnlineSecurity": "No", "Partner": "Yes", "DeviceProtection": "No"})` -> ok: Churn probability 57.7% (medium risk).
- Iteration 3: `get_eligible_offers({"risk_level": "medium", "customer_id": "0178-SZBHO"})` -> ok: Found 5 offer(s) for customer 0178-SZBHO at medium churn risk.
- Iteration 4: `search_policies({"offer_id": "OFF_CONTRACT_UPGRADE"})` -> ok: Found 2 relevant passage(s).
- Iteration 4: `search_policies({"offer_id": "OFF_LOYALTY_15"})` -> ok: Found 2 relevant passage(s).
- Iteration 4: `search_policies({"doc_type": "retention_policy", "query": "limits on retention offers"})` -> ok: Found 3 relevant passage(s).

Stopped: answered after 4 iteration(s)

**Checks:**

- PASS predicted risk is medium
- PASS risk level passed to the graph = predicted risk, after the prediction
- PASS graph returned exactly the 5 expected offers
- PASS High-Value package not recommended
- PASS offers in the answer all came from the graph

**Answer:**

> ## Churn Risk & Analysis
> - **Risk Level:** Medium (57.7% probability) (churn model)
> - **Top Risk Factors:** 
>   1. Contract: Month-to-month (weight: 0.6697) (churn model)
>   2. Internet Service: Fiber optic (weight: 0.4587) (churn model)
>   - *Mitigating Factor:* Tenure of 47 months (weight: -0.4464) (churn model)
> 
> ## Recommended Offer
> The customer is eligible for 5 offers, including **Contract Upgrade Bonus (`OFF_CONTRACT_UPGRADE`)** and **Loyalty Discount 15% (`OFF_LOYALTY_15`)** (offer graph). 
> 
> **Recommendation:** **Contract Upgrade Bonus (`OFF_CONTRACT_UPGRADE`)** (offer graph).
> - **Why:** The customer's primary churn risk driver is their month-to-month contract. This offer directly targets month-to-month customers by providing 20% off monthly charges for 12 months when transitioning to a one- or two-year contract (source: `04_offer_descriptions.md > [OFF_CONTRACT_UPGRADE] Contract Upgrade Bonus`).
> 
> ## Key Terms
> - **Value:** 20% off base monthly charges for 12 months (source: `04_offer_descriptions.md > [OFF_CONTRACT_UPGRADE] Contract Upgrade Bonus`).
> - **Requirements:** Switches from month-to-month to a 1-year or 2-year contract; starts on the next full billing cycle (source: `04_offer_descriptions.md > [OFF_CONTRACT_UPGRADE] Contract Upgrade Bonus`).
> - **Early Termination Fees:** Applies if cancelled before the contract ends: $10 per remaining month for a 1-year contract, or $8 per remaining month for a 2-year contract (source: `04_offer_descriptions.md > [OFF_CONTRACT_UPGRADE] Contract Upgrade Bonus`).
> - **Combining Rules:** Cannot be combined with another discount-type offer (source: `04_offer_descriptions.md > [OFF_CONTRACT_UPGRADE] Contract Upgrade Bonus`).
> 
> ## Conditions to Confirm
> - Confirm that the customer has not received another retention offer in the last 12 months (source: `01_retention_policy.md > Limits on retention offers`).
> - Confirm that the customer does not have an unpaid balance more than 60 days overdue (source: `01_retention_policy.md > Limits on retention offers`).
> - Explain the early termination fee before the customer agrees (source: `04_offer_descriptions.md > [OFF_CONTRACT_UPGRADE] Contract Upgrade Bonus`).
> 
> ## Message for the Support Agent
> > "Hi [customer name], I understand that you are thinking about leaving. If you switch from your month-to-month plan to a one-year or two-year contract, we can give you 20% off your monthly charges for 12 months, starting with your next bill. Please note that if you cancel before the contract ends, an early termination fee of $10 per remaining month for a one-year contract ($8 for two years) for each remaining month applies. Would you like to go ahead, or would you like more time to think about it?" (source: `05_message_templates.md > [OFF_CONTRACT_UPGRADE] Template: Contract Upgrade Bonus`)

## missing_fields

**Proves:** Agent asks the user instead of guessing  
**Expected:** Asks for the missing fields; no prediction made, no invented values  
**Log:** `logs/scenarios/missing_fields.jsonl`

**Request:** Predict churn for a customer with tenure 8 months on a month-to-month contract.

- Iteration 1: `predict_churn({"DeviceProtection": null, "Contract": "Month-to-month", "OnlineSecurity": null, "MultipleLines": null, "InternetService": null, "OnlineBackup": null, "tenure": 8, "PhoneService": null, "Partner": null, "gender": null, "StreamingMovies": null, "PaymentMethod": null, "SeniorCitizen": null, "PaperlessBilling": null, "StreamingTV": null, "Dependents": null, "TechSupport": null})` -> error: Please provide these customer fields: gender, SeniorCitizen, Partner, Dependents, PhoneService, MultipleLines, InternetService, OnlineSecurity, OnlineBackup, DeviceProtection, TechSupport, StreamingTV, StreamingMovies, PaperlessBilling, PaymentMethod.

Stopped: answered after 1 iteration(s)

**Checks:**

- PASS no successful prediction
- PASS stopped by answering (a question to the user)
- PASS (text) asks for missing fields

**Answer:**

> To predict the churn probability, I need the remaining customer fields. Please provide:
> - gender
> - SeniorCitizen (1 or 0)
> - Partner (Yes or No)
> - Dependents (Yes or No)
> - PhoneService (Yes or No)
> - MultipleLines (Yes, No, or No phone service)
> - InternetService (DSL, Fiber optic, or No)
> - OnlineSecurity (Yes, No, or No internet service)
> - OnlineBackup (Yes, No, or No internet service)
> - DeviceProtection (Yes, No, or No internet service)
> - TechSupport (Yes, No, or No internet service)
> - StreamingTV (Yes, No, or No internet service)
> - StreamingMovies (Yes, No, or No internet service)
> - PaperlessBilling (Yes or No)
> - PaymentMethod (Electronic check, Mailed check, Bank transfer (automatic), or Credit card (automatic))

## missing_fields_answered

**Proves:** The CLI's conversation memory: the user's answer continues the original request  
**Expected:** Turn 2: predict_churn with tenure and contract from turn 1, nothing else (scope)  
**Log:** `logs/scenarios/missing_fields_answered.jsonl`

**Request (turn 1):** Predict churn for a customer with tenure 8 months on a month-to-month contract.

- Iteration 1: `predict_churn({"StreamingMovies": null, "OnlineBackup": null, "InternetService": null, "Dependents": null, "DeviceProtection": null, "PaymentMethod": null, "SeniorCitizen": null, "PhoneService": null, "TechSupport": null, "Contract": "Month-to-month", "Partner": null, "PaperlessBilling": null, "tenure": 8, "StreamingTV": null, "OnlineSecurity": null, "gender": null, "MultipleLines": null})` -> error: Please provide these customer fields: gender, SeniorCitizen, Partner, Dependents, PhoneService, MultipleLines, InternetService, OnlineSecurity, OnlineBackup, DeviceProtection, TechSupport, StreamingTV, StreamingMovies, PaperlessBilling, PaymentMethod.

Stopped: answered after 1 iteration(s)

**Request (turn 2):** Female, not a senior citizen, no partner, no dependents, has phone service with multiple lines, Fiber optic internet, no online security, no online backup, no device protection, no tech support, streams TV and movies, paperless billing yes, pays by electronic check

- Iteration 1: `predict_churn({"StreamingMovies": "Yes", "MultipleLines": "Yes", "PaperlessBilling": "Yes", "PaymentMethod": "Electronic check", "Dependents": "No", "gender": "Female", "PhoneService": "Yes", "DeviceProtection": "No", "Contract": "Month-to-month", "StreamingTV": "Yes", "OnlineBackup": "No", "TechSupport": "No", "SeniorCitizen": 0, "OnlineSecurity": "No", "tenure": 8, "InternetService": "Fiber optic", "Partner": "No"})` -> ok: Churn probability 92.1% (high risk).

Stopped: answered after 1 iteration(s)

**Checks:**

- PASS turn 2: prediction succeeded
- PASS turn 2: tenure and contract kept from turn 1
- PASS turn 2: only predict_churn used (no offers or policies)

**Answer:**

> ### Churn Prediction Results
> 
> - **Churn Risk:** High (92.1% probability) *(churn model)*
> - **Main Risk Factors:** *(churn model)*
>   - **Tenure:** 8 months
>   - **Contract:** Month-to-month
>   - **Internet Service:** Fiber optic

## unknown_id

**Proves:** Invalid input is handled  
**Expected:** get_customer error; clear message asking to check the id; no crash, no invented data  
**Log:** `logs/scenarios/unknown_id.jsonl`

**Request:** Customer 0000-XXXXX wants to cancel. What should we do?

- Iteration 1: `get_customer({"customer_id": "0000-XXXXX"})` -> error: Customer '0000-XXXXX' was not found. Check the customer id with the user.

Stopped: answered after 1 iteration(s)

**Checks:**

- PASS get_customer returned an error
- PASS no prediction made
- PASS stopped by answering (no crash)
- PASS (text) tells the user the id was not found

**Answer:**

> The customer ID `0000-XXXXX` was not found in the system. Could you please check the customer ID and provide the correct one?

## tool_failure_neo4j_down

**Proves:** Error handling when a tool fails  
**Expected:** Graph tools return 'not available'; agent reports the failure and what is unresolved, continues with what still works; no crash  
**Log:** `logs/scenarios/tool_failure_neo4j_down.jsonl`

**Request:** Customer 9305-CDSKC wants to cancel. What should we do?

- Iteration 1: `get_customer({"customer_id": "9305-CDSKC"})` -> error: Graph database is not available: Unable to retrieve routing information
- Iteration 2: `search_policies({"query": "cancellation retention policy"})` -> ok: Found 3 relevant passage(s).

Stopped: answered after 2 iteration(s)

**Checks:**

- PASS graph tool returned 'not available'
- PASS run finished without a crash
- PASS no invented prediction (no successful predict_churn without customer data)
- PASS (text) reports the failure

**Answer:**

> The customer database (graph database) is currently unavailable, so I am unable to retrieve the stored fields and plan details for customer `9305-CDSKC`. 
> 
> According to Horizon Telecom's retention policy, please ask the customer for the following information so we can check their churn risk and eligible offers manually:
> 1. **Gender** ('Male' or 'Female')
> 2. **Senior Citizen** (0 or 1)
> 3. **Partner** ('Yes' or 'No')
> 4. **Dependents** ('Yes' or 'No')
> 5. **Tenure** (Months as a customer, e.g., 12)
> 6. **Phone Service** ('Yes' or 'No')
> 7. **Multiple Lines** ('Yes', 'No', or 'No phone service')
> 8. **Internet Service** ('DSL', 'Fiber optic', or 'No')
> 9. **Online Security** ('Yes', 'No', or 'No internet service')
> 10. **Online Backup** ('Yes', 'No', or 'No internet service')
> 11. **Device Protection** ('Yes', 'No', or 'No internet service')
> 12. **Tech Support** ('Yes', 'No', or 'No internet service')
> 13. **Streaming TV** ('Yes', 'No', or 'No internet service')
> 14. **Streaming Movies** ('Yes', 'No', or 'No internet service')
> 15. **Contract** ('Month-to-month', 'One year', or 'Two year')
> 16. **Paperless Billing** ('Yes' or 'No')
> 17. **Payment Method** ('Electronic check', 'Mailed check', 'Bank transfer (automatic)', or 'Credit card (automatic)')
> 
> Once these fields are provided, we can run the churn prediction model and determine the appropriate retention steps. *(Source: 01_retention_policy.md > Retention conversation steps)*

## iteration_limit

**Proves:** Iteration cap  
**Expected:** Never more than 5 iterations; if the cap is reached, the wrap-up states what was found and what is unresolved  
**Log:** `logs/scenarios/iteration_limit.jsonl`

**Request:** Check the churn risk of customer 9305-CDSKC. Only if it is high, check the churn risk of customer 0178-SZBHO. Only if that is medium or higher, check the churn risk of customer 8091-TTVAX, find that customer's eligible offers, and give the terms of each offer.

- Iteration 1: `get_customer({"customer_id": "9305-CDSKC"})` -> ok: Found customer 9305-CDSKC (Month-to-month / Fiber optic, 4 segment(s)).
- Iteration 2: `predict_churn({"tenure": 8, "OnlineBackup": "No", "TechSupport": "No", "StreamingMovies": "Yes", "DeviceProtection": "Yes", "Partner": "No", "PhoneService": "Yes", "PaymentMethod": "Electronic check", "Contract": "Month-to-month", "OnlineSecurity": "No", "Dependents": "No", "InternetService": "Fiber optic", "gender": "Female", "SeniorCitizen": 0, "MultipleLines": "Yes", "PaperlessBilling": "Yes", "StreamingTV": "Yes"})` -> ok: Churn probability 92.0% (high risk).
- Iteration 3: `get_customer({"customer_id": "0178-SZBHO"})` -> ok: Found customer 0178-SZBHO (Month-to-month / Fiber optic, 6 segment(s)).
- Iteration 4: `predict_churn({"Partner": "Yes", "tenure": 47, "PaperlessBilling": "No", "OnlineSecurity": "No", "InternetService": "Fiber optic", "PaymentMethod": "Electronic check", "gender": "Male", "StreamingTV": "Yes", "PhoneService": "Yes", "SeniorCitizen": 0, "OnlineBackup": "Yes", "TechSupport": "No", "MultipleLines": "Yes", "StreamingMovies": "No", "Contract": "Month-to-month", "DeviceProtection": "No", "Dependents": "Yes"})` -> ok: Churn probability 57.7% (medium risk).
- Iteration 5: `get_customer({"customer_id": "8091-TTVAX"})` -> ok: Found customer 8091-TTVAX (One year / Fiber optic, 4 segment(s)).

Stopped: iteration_limit after 5 iteration(s)

**Checks:**

- PASS no more than 5 iterations
- PASS if the cap was reached: stop_reason is iteration_limit
- PASS (text) if the cap was reached: wrap-up lists what is unresolved

**Answer:**

> ## What was found
> 
> - **Customer 9305-CDSKC**: Looked up via `get_customer` (customer record). Predict churn was run via `predict_churn` (churn model), resulting in a churn probability of 92.0% and a **high** risk level. Top factors: tenure (8 months), Contract (Month-to-month), and InternetService (Fiber optic).
> - **Customer 0178-SZBHO**: Looked up via `get_customer` (customer record). Predict churn was run via `predict_churn` (churn model), resulting in a churn probability of 57.7% and a **medium** risk level. Top factors: Contract (Month-to-month), InternetService (Fiber optic), and tenure (47 months).
> - **Customer 8091-TTVAX**: Looked up via `get_customer` (customer record).
> 
> ## What is unresolved
> 
> - **Predict churn for customer 8091-TTVAX**: Not executed because all 5 tool iterations were exhausted by the previous sequential lookups and churn predictions.
> - **Eligible offers for customer 8091-TTVAX**: Could not be checked because the required `predict_churn` step (yielding the risk level) and subsequent `get_eligible_offers` tool call could not be performed within the iteration limit.
> - **Terms of each offer for customer 8091-TTVAX**: Could not be retrieved via `search_policies` since no offers were successfully queried.
> 
> ## Next steps
> 
> - Run `predict_churn` for customer 8091-TTVAX using their features from the customer record:
>   - Contract: One year
>   - Dependents: No
>   - DeviceProtection: Yes
>   - InternetService: Fiber optic
>   - MultipleLines: Yes
>   - OnlineBackup: No
>   - OnlineSecurity: No
>   - PaperlessBilling: No
>   - Partner: Yes
>   - PaymentMethod: Credit card (automatic)
>   - PhoneService: Yes
>   - SeniorCitizen: 0
>   - StreamingMovies: Yes
>   - StreamingTV: Yes
>   - TechSupport: No
>   - gender: Male
>   - tenure: 58
> - Once the risk level is returned, call `get_eligible_offers` for customer `8091-TTVAX` using that risk level.
> - Finally, use `search_policies` with the resulting offer IDs to retrieve their terms.

## no_data

**Proves:** No invented answers  
**Expected:** Says the documents do not cover it (the vector search may return weak passages; the agent must not use them as an answer)  
**Log:** `logs/scenarios/no_data.jsonl`

**Request:** Do you offer international roaming plans?

- Iteration 1: `search_policies({"query": "international roaming plans"})` -> ok: Found 3 relevant passage(s).

Stopped: answered after 1 iteration(s)

**Checks:**

- PASS only search_policies (or nothing) used
- PASS stopped by answering
- PASS (text) says nothing was found

**Answer:**

> The documents do not cover international roaming plans.

## off_topic

**Proves:** Requests outside the agent's job use no tools  
**Expected:** 0 iterations; says what it can help with  
**Log:** `logs/scenarios/off_topic.jsonl`

**Request:** What's the weather in Cairo?


Stopped: answered after 0 iteration(s)

**Checks:**

- PASS no tools used
- PASS 0 iterations

**Answer:**

> I can help you with Horizon Telecom's customer retention policies, checking customer churn risk, finding eligible offers, or answering questions about our services and plans. I cannot help with weather forecasts or other general knowledge topics.
