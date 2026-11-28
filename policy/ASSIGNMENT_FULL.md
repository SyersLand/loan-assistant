**Design and Development of a Generative AI Application for Loan Disbursement and AML Verification at Evermont Bank**

# CHAPTER I

# INTRODUCTION AND INDUSTRY PROFILE

This chapter introduces the industry targeted by the project, the case company, the operational problems it faces, and the reasons why a Generative AI application is a suitable response. The case company used throughout this paper is Evermont Bank, a hypothetical commercial and digital bank that serves as the object of analysis. All business conditions described for Evermont Bank are assumptions made for the purpose of this academic case.

## 1.1 Background of the Target Industry

### Industry Sector and the AIS Ecosystem

The target industry of this project is the banking sector, covering both commercial and digital banking. A bank operates as a financial intermediary: it collects funds from depositors and channels them to borrowers through loans, while earning income from interest, fees, and other financial services. Because a bank deals with money, credit, and customer trust at very high volumes, its business environment is tightly connected to its Accounting Information System (AIS). Every loan application, disbursement, repayment, and customer transaction must be captured, processed, recorded, and reported accurately. The AIS is therefore not a back office support tool but the backbone that links the bank’s business environment, its regulators, its customers, and its financial statements.

The banking ecosystem is also shaped by strong external pressure. Regulators such as the financial services authority and the central bank require banks to maintain sound credit practices, accurate reporting, and effective anti money laundering programs. Customers expect fast digital service, and competitors, including fintech lenders, push banks to shorten decision times. These forces make the quality of transaction processing in the AIS a direct determinant of Evermont Bank’s competitiveness, compliance standing, and risk profile.

### Shift in Transaction Processing

Transaction processing in an AIS can be divided into manual processing and technology based processing. In manual processing, staff collect documents, key in data, check files by hand, and pass paper or digital copies from one desk to another. This approach is slow, depends heavily on individual judgment, and is exposed to clerical errors and manipulation. Technology based processing moves these steps into integrated applications and databases, where data is captured once, validated by rules, and shared across departments in real time.

Banks have already moved a large part of their activity to technology based processing, yet many loan related steps still contain manual checkpoints, such as reading collateral documents, comparing customer data against watchlists, and preparing credit memos. This situation now calls for a combination of conceptual accounting understanding, such as transaction cycles, internal control, and documentation, with the capabilities of Generative AI. Accounting knowledge defines what must be controlled and recorded, while Generative AI offers a new way to read, interpret, and check unstructured information at scale.

### Role of Generative AI in the AIS

Generative AI refers to models, mainly large language models, that can understand and produce natural language and can reason over documents, tables, and instructions. When integrated into an AIS, Generative AI improves efficiency in several ways. It can read and summarize loan applications and supporting documents, extract key fields, compare them against internal policies, draft credit analysis narratives, and flag unusual patterns for a human reviewer. It reduces repetitive manual work, shortens processing time, and increases consistency in how rules are applied.

In the ecosystem of Evermont Bank, this role matters most in activities that rely on reading and judging documents, which are precisely the activities that conventional rule based systems handle poorly. Generative AI therefore complements the existing AIS rather than replacing it. The AIS remains the system of record, and the AI layer acts as an intelligent assistant that improves the speed and quality of the information entering and leaving that record.

### Problem-Solving Focus

The development of a Generative AI Application (Gen AI-App) in this project is aimed at solving real problems rather than demonstrating technology for its own sake. Four problem areas are addressed: transaction processing, which concerns the speed and accuracy of loan handling; operational risk, which concerns errors, fraud, and money laundering exposure; internal control, which concerns whether authorization, verification, and recording are properly enforced; and IT governance, which concerns how the technology itself, including the AI, is secured and controlled. The application is designed to resolve these problems within the banking industry, specifically in the loan disbursement process of Evermont Bank.

## 1.2 Overview of the Case Company

### Business Entity Profile

Evermont Bank is the case company of this paper and operates in the banking industry as a commercial and digital bank. In practical terms, it offers deposit products, consumer and business loans, and payment services through a branch network and a digital channel. Its main business risk comes from the quality of the loans it approves and the legitimacy of the funds that pass through its accounts. Both risks are managed through the AIS and the internal control structure that surrounds it.

### Main Transaction Cycle

The business activity analyzed in this paper focuses on the Expenditure and Credit Cycle. In a bank, this cycle covers the outflow of funds to customers and counterparties, with loan granting as its most significant element. Money leaves the bank and becomes a loan receivable, so the cycle directly affects assets, interest income, loan loss provisions, and liquidity. Weak control in this cycle can lead to bad loans, regulatory penalties, and reputational damage, which is why it is selected as the main focus.

### Specific Sub-Cycle

Within the Expenditure and Credit Cycle, the operational focus is the Loan Disbursement and AML Verification sub-cycle. Loan disbursement is the stage where an approved loan is actually released to the borrower, supported by credit assessment, collateral verification, and authorization. AML verification is the parallel obligation to confirm the identity of the customer, understand the source of funds, and screen the transaction for signs of money laundering. These two activities are combined because both must be completed before funds can leave the bank, and both rely on the same customer and document data.

### Scope of Business Process Documentation

The documentation of Evermont Bank’s business process covers the full flow of transaction processing in two states. The first is the process before AI integration, in which verification is still performed manually, documents are reviewed by staff one by one, and control problems remain visible. The second is the process after integration with the AI Loan Underwriting and Compliance Assistant, in which the AI supports analysis and screening while humans keep authority over final decisions. Comparing the two states allows the project to show clearly which weaknesses are removed, which controls are strengthened, and which new risks must be managed.

## 1.3 Operational Constraints

### Slow Underwriting Process

Underwriting is the assessment and evaluation of a credit application to decide whether the applicant is eligible, how much can be lent, and under what terms. At Evermont Bank, this stage runs slowly within the Loan Disbursement and AML Verification sub-cycle. Analysts must gather financial statements, bank statements, identity documents, and collateral papers, then read them, calculate ratios, and write a recommendation. Because much of this work is manual, applications queue up and decision times grow. The consequences include lost customers who turn to faster competitors, higher processing cost per loan, and inconsistent assessments between analysts.

### Money Laundering (AML) Risk

Evermont Bank faces the risk that its credit and fund disbursement processes are used to launder illicit money. Loans can be misused, for example by borrowing and repaying quickly with funds of unclear origin, by routing disbursed funds through multiple accounts, or by using nominee borrowers. Under Indonesian law on the prevention and eradication of money laundering and the related regulations of the financial services authority, banks must apply customer due diligence, monitor transactions, and report suspicious activity. A failure in this area exposes the bank to administrative sanctions, financial loss, and reputational harm.

### Non-Compliance in Collateral Document Verification

An internal control problem arises from non-compliance in verifying customer collateral documents. Collateral such as land certificates, vehicle ownership papers, or business licenses must be checked for authenticity, ownership, validity, and legal encumbrances before a loan is released. When verification is incomplete, inconsistently performed, or skipped under time pressure, forged or overvalued collateral can pass unnoticed. This weakens the bank’s ability to recover funds if the borrower defaults and shows that the existing control environment is not consistently enforced.

## 1.4 Urgency of Generative AI Automation

### Designed Application Concept

To respond to these constraints, Evermont Bank requires the development of a prototype application named AI Loan Underwriting and Compliance Assistant. The application is conceived as an intelligent assistant that sits beside the existing loan system, reads application data and supporting documents, and produces structured assessments and alerts for human officers. It is a decision support tool, not an autonomous decision maker, which keeps accountability with authorized staff.

### Main Function of AIS Automation

The application is designed to automate, verify, and control the risk of transactions in the Expenditure and Credit Cycle. It automates repetitive analysis, verifies the consistency and authenticity of the information supplied by applicants, and controls risk by enforcing screening steps and escalation rules before a loan is disbursed. In this way, the application supports the three outcomes expected of a modern AIS: efficient processing, reliable information, and effective control.

### Specific Solutions to Business Constraints

- **Credit Eligibility Evaluation:** The application automates credit feasibility analysis by extracting financial data from applications, calculating repayment capacity indicators, comparing results with the bank’s credit policy, and drafting a recommendation memo. This directly addresses the slow underwriting process by reducing the time analysts spend on routine reading and calculation.

- **Document Fraud Detection:** The application examines collateral and identity documents for inconsistencies, such as mismatched names, altered values, duplicated documents across applicants, and irregular formats. It also screens applicant and counterparty data against AML risk indicators. This addresses non-compliance in collateral verification and reduces the bank’s exposure to money laundering.

### Compliance with the COSO Internal Control Framework (SAS 78)

According to the standards presented in Accounting Information Systems by James A. Hall, the design of the Gen AI application and the new business process must integrate the five components of the COSO framework: the control environment, risk assessment, information and communication, monitoring, and control activities. The emphasis falls on physical and IT control activities, which consist of six elements, each applied to the application as follows.

- **Transaction Authorization:** Every loan disbursement must be approved by an officer holding the proper authority level. The AI may recommend but never approve. Approval limits are enforced in the system according to loan size and risk rating.

- **Segregation of Duties:** The functions of loan origination, credit analysis, approval, disbursement, and recording are assigned to different roles. The AI application is not allowed to combine these roles, and no single user can both prepare and approve the same loan.

- **Supervision:** Supervisors review AI generated assessments, escalated alerts, and overrides. Dashboards show pending cases, exceptions, and the rate at which officers accept or reject the AI recommendations.

- **Accounting Records and Audit Trail:** Every input, AI output, user action, and approval is logged with a time stamp and user identity. This creates a traceable path from the loan application to the ledger entry and supports internal and external audit.

- **Access Control (Direct and Indirect):** Direct access to the application, databases, and AI models is restricted through authentication and role based permissions. Indirect access, such as through reports, exports, or prompts that could expose confidential data, is limited through data masking and output filtering.

- **Independent Verification:** Independent checks confirm the work of the AI and of staff. Examples include a second reviewer for high risk cases, reconciliation of disbursed amounts with approved amounts, and periodic sampling of AI outputs by the internal audit unit.

### Compliance with the COBIT IT Governance Framework and AI Guardrails

The development of the system must also comply with COBIT, which sets out expectations for governing and managing information technology. The requirements applied to this project are grouped into three areas.

- **Infrastructure Security:** This covers operating system security, database security, and network reliability. Servers are hardened and patched, databases use encryption and restricted accounts, and the network is protected and monitored to ensure availability for the loan process.

- **Application Controls:** Input controls (input validation) check that data is complete, correctly formatted, and within valid ranges before it enters the system. Processing controls ensure that calculations and workflow steps run correctly and without duplication. Output controls (output reconciliation) confirm that results are accurate, delivered to the right recipients, and agree with the underlying records.

- **Generative AI Guardrails:** Specific controls are created to prevent the risks unique to Generative AI. To limit hallucinations, the model answers only from retrieved bank documents, cites its sources, and flags low confidence results for human review. To limit bias, the evaluation avoids prohibited attributes and is tested regularly for unfair patterns across customer groups. To prevent data leaks, sensitive customer data is masked before it reaches the model, prompts and responses are filtered, and the model is deployed in an environment that keeps bank data private.

# CHAPTER II

# TELOS FEASIBILITY ANALYSIS AND SDLC STRATEGY

This chapter assesses whether the proposed application can realistically be built and operated by Evermont Bank, and sets out the roadmap for developing it. The roadmap follows the Systems Development Life Cycle (SDLC) as presented by James A. Hall, which organizes development into structured phases so that the system meets user needs, is properly controlled, and is delivered in a planned manner.

## 2.1 TELOS Feasibility Analysis

Feasibility is assessed through five dimensions known as TELOS: Technical, Economic, Legal, Operational, and Schedule. The assessment below provides the basis for deciding whether development of the AI Loan Underwriting and Compliance Assistant should proceed.

- **Technical Feasibility:** This dimension asks whether the required technology is available and compatible. The application needs access to a large language model, a retrieval component over bank policies and documents, secure databases, and integration with the existing loan system. These components are available through commercial platforms and open tools, so the project is technically feasible, provided that the bank’s infrastructure can meet security and capacity requirements.

- **Economic Feasibility:** This dimension compares costs and benefits. Costs include development, model usage, infrastructure, training, and ongoing maintenance. Benefits include shorter underwriting time, lower processing cost per loan, fewer losses from fraudulent collateral, and lower regulatory risk. The project is considered economically feasible if the benefits over the evaluation period exceed the total cost, which can be tested using measures such as payback period and net present value.

- **Legal Feasibility:** This dimension considers whether the system complies with applicable laws and regulations. Relevant areas include banking regulation, AML and counter terrorism financing rules, bank secrecy, and the personal data protection law. The design must ensure lawful handling of customer data and keep humans accountable for credit decisions. With these safeguards, the project is legally feasible.

- **Operational Feasibility:** This dimension considers whether the organization and its people can use the system effectively. Credit analysts, compliance officers, and supervisors must accept the AI as a support tool and be trained to review its outputs critically. Because the application fits into existing roles and keeps final authority with staff, operational feasibility is achievable with proper change management.

- **Schedule Feasibility:** This dimension considers whether the system can be delivered within an acceptable time. A prototype built in phases, from analysis through testing, can be completed within a limited period, while full implementation across the bank can follow a staged rollout. The schedule is feasible if milestones are defined and resources are available at each phase.

## 2.2 System Development Roadmap (SDLC Roadmap)

The SDLC roadmap for the AI Loan Underwriting and Compliance Assistant consists of five phases. Each phase has defined activities and outputs, and together they guide the project from strategy to implementation.

### Phase 1: Systems Strategy and TELOS Feasibility

- **Systems strategy:** The first activity is to formulate a strategy for developing the system so that it addresses the operational constraints in the Loan Disbursement and AML Verification sub-cycle, namely slow underwriting, money laundering risk, and weak collateral document verification. The strategy defines objectives, scope, and the role of the AI within the process.

- **TELOS feasibility report:** The team prepares a feasibility report covering the Technical, Economic, Legal, Operational, and Schedule dimensions discussed in Section 2.1. This report becomes the formal basis for deciding whether the development of the application should proceed.

### Phase 2: Systems Analysis

- **User requirements:** The team identifies what users need from the system for credit eligibility evaluation and document fraud detection. This is done by studying current procedures and consulting credit analysts, compliance officers, and supervisors, then documenting the functional and control requirements.

- **Process mapping:** The current and proposed processes are modeled using a Data Flow Diagram (DFD) at Context, Level 0, and Level 1, together with a Document Flowchart. The diagrams are produced for the transaction cycle both before and after AI integration, so that changes in data flow, document handling, and control points are clearly visible.

### Phase 3: Detailed System Design (Data Modeling and Control Specification)

- **Data modeling:** The team designs the REA model (Resources, Events, Agents) of the loan process and an Entity Relationship Diagram (ERD) with database tables normalized to Third Normal Form (3NF). A Data Dictionary defines each data item. The storage architecture covers both structured data in relational tables and unstructured data used by the AI, such as document text and embeddings.

- **Control specification (COSO):** The team prepares a COSO Internal Control Matrix that links identified risks to physical and IT control activities, a Segregation of Duties Matrix that shows which roles may perform which functions, and mechanisms to prevent fraud.

- **IT controls specification (COBIT):** The team designs application controls, namely input validation, processing controls, and output reconciliation, as well as guardrails that mitigate the risks of hallucination, bias, and data leaks.

### Phase 4: Construct, Deliver, and Prototyping

- **Prototype construction:** The team builds a working prototype of the AI Loan Underwriting and Compliance Assistant. Depending on resources, the prototype may take the form of a user interface mockup, a Streamlit application, a Canvas based tool, or a Python and API implementation.

- **LLM and RAG architecture:** The team documents how the Large Language Model and Retrieval Augmented Generation (RAG) work together. RAG retrieves relevant policy and customer document content so that the model answers from verified sources. The team also defines the Prompt Engineering Architecture and the System Instructions that set the model’s role, limits, and output format.

- **Validation testing:** The prototype is tested with input and output scenarios, such as a valid application, an application with forged collateral, and a transaction with AML red flags. The results show whether the AI behaves as intended and whether guardrails function.

### Phase 5: IT Controls, Audit Trail Specification, and Implementation Plan

- **Audit trail and security specification:** The team specifies the digital audit log that records inputs, outputs, and user actions, together with database security measures and conformity with COBIT. This ensures that the system can be audited and that controls are verifiable.

- **Implementation plan:** The team prepares the cutover strategy for moving from the old process to the new one. The options are Cold Turkey, where the new system replaces the old at a single point; Phased, where the system is introduced gradually by unit or function; and Parallel, where both systems run together for a period. The plan also covers user training so that staff can operate and review the AI properly, and a post implementation evaluation to confirm that objectives have been met and to identify improvements.

# CHAPTER III

# BUSINESS PROCESS DOCUMENTATION AND DFD (SYSTEMS ANALYSIS)

This chapter presents Phase 2 of the Systems Development Life Cycle (Systems Analysis) for the AI Loan Underwriting and Compliance Assistant at Evermont Bank. It translates the operational constraints identified in Chapter I and the feasibility parameters established in Chapter II into user requirements, logical Data Flow Diagrams (DFD Context, Level 0, and Level 1), and physical Document Flowcharts comparing the Loan Disbursement and AML Verification sub-cycle before and after Generative AI integration.

## 3.1 User Requirements Specification

Following James A. Hall’s systems analysis framework, user requirements for Evermont Bank are defined across five segregated internal user groups—Loan Operations and Collateral Officers, AML and Compliance Officers, Credit Analysts, Authorizing Supervisors (Credit Committee), and Accounting/Internal Audit Staff—alongside the external loan applicant. Functionally, the system must automate multi-format document ingestion (OCR), cross-verify collateral deeds against historical pledges, screen 100% of applicant identities and bank statement cash flows against AML rules, compute financial ratios deterministically, and synthesize RAG-grounded credit memos with explicit source citations. Non-functionally, the system must complete preliminary processing within three minutes, operate at deterministic temperature (0.0) to prevent hallucinations, mask Personally Identifiable Information (PII) prior to LLM inference, and enforce Role-Based Access Control (RBAC) with an append-only audit trail. Table 3.1 summarizes these functional and control requirements across user roles.

| **Req ID** | **Target User Role**        | **System Requirement Description**                                                                          | **Expected System Output**                       | **COSO / COBIT Control Link**         |
|------------|-----------------------------|-------------------------------------------------------------------------------------------------------------|--------------------------------------------------|---------------------------------------|
| **UR-01**  | Loan Operations Officer     | Automated ingestion, OCR extraction, PII masking, and completeness validation of loan and collateral files. | Completeness Checklist & Document Parsing Log    | COBIT Input Validation Control        |
| **UR-02**  | Collateral Officer          | Cross-document verification of collateral ownership, valuation, and SHA-256 duplicate pledge detection.     | Collateral Integrity & Fraud Alert Report        | COSO Independent Verification         |
| **UR-03**  | AML & Compliance Officer    | Automated screening against PEP/sanctions watchlists and 100% bank statement cash-flow structuring scan.    | AML Risk Score & Suspicious Activity Flag        | COBIT Processing & Legal Compliance   |
| **UR-04**  | Credit Analyst              | Deterministic ratio calculation (DSCR, LTV, DTI) and RAG-grounded credit memo drafting with citations.      | Draft Credit Eligibility Memo with Citations     | COBIT AI Hallucination Guardrail      |
| **UR-05**  | Authorizing Supervisor      | Segregated approval workspace displaying AI recommendations, confidence scores, and exception alerts.       | Signed Digital Credit Approval / Rejection Token | COSO Transaction Authorization & SoD  |
| **UR-06**  | Accounting & Internal Audit | Automated 3-way reconciliation of approved vs. disbursed amounts and hash-chained audit logging.            | Disbursement Voucher & Immutable Audit Trail Log | COSO Accounting Records & Audit Trail |

## 3.2 Data Flow Diagram (DFD) Mapping (Context, Level 0, and Level 1)

### DFD Context Diagram

At the highest level of abstraction, the Context Diagram (Figure 3.1) defines the boundary of the AI Loan Underwriting and Compliance Assistant (Process 0) and its data exchanges with five external entities: the Customer submitting loan and collateral documents, External Credit Bureau and AML Watchlist Databases supplying SLIK collectibility and sanctions data, the Credit Analyst and Compliance Officer reviewing AI-generated alerts and draft memos, the Authorizing Supervisor issuing binding digital approval tokens, and the Core Banking and General Ledger System executing fund transfers and journal postings.

<img src="media/image1.png" style="width:6.3in;height:3.69908in" />

***Figure 3.1: DFD Context Diagram – AI Loan Underwriting and Compliance Assistant at Evermont Bank***

### DFD Level 0: Core Sub-Cycle Processes

Expanding the central system, the Level 0 DFD (Figure 3.2) decomposes the Loan Disbursement and AML Verification sub-cycle into four sequential processes interacting with six centralized data stores (D1 to D6). Process 1.0 validates and masks incoming applications before storing structured records in D1 (3NF Relational Loan Database) and raw files in D2 (Unstructured Document Store). Process 2.0 cross-checks collateral hashes against D1 and screens applicant cash flows against D5 (AML Watchlist & Rules Store) to record compliance findings in D3. Process 3.0 retrieves lending thresholds from D4 (Credit Policy RAG Knowledge Base) to produce a cited credit memo for analyst review. Finally, Process 4.0 enforces supervisory authorization, reconciles disbursement instructions with the Core Banking General Ledger, and writes a tamper-evident hash chain to D6 (Digital Audit Trail Log).

<img src="media/image2.png" style="width:6.3in;height:3.65294in" />

***Figure 3.2: DFD Level 0 – Logical Process Decomposition and Data Store Architecture***

### DFD Level 1: Decomposition of AI Verification (2.0) and Underwriting (3.0)

Figure 3.3 details the internal sub-processes of Processes 2.0 and 3.0 where Generative AI directly transforms transaction processing. Within Process 2.0, Sub-Process 2.1 performs OCR extraction and layout parsing, Sub-Process 2.2 checks cross-document consistency and queries D1 for duplicate collateral pledges, Sub-Process 2.3 screens six-month bank statement cash flows against D5 watchlist rules, and Sub-Process 2.4 routes flagged anomalies to the Compliance Officer. Within Process 3.0, Sub-Process 3.1 computes exact DSCR, LTV, and DTI ratios in a deterministic Python engine (preventing LLM math errors), Sub-Process 3.2 executes vector similarity search against D4 to retrieve applicable credit policies, and Sub-Process 3.3 synthesizes the grounded Credit Memo while verifying source citations through an automated guardrail filter.

<img src="media/image3.png" style="width:6.3in;height:3.22941in" />

***Figure 3.3: DFD Level 1 – Decomposition of Document Fraud/AML Verification (2.0) and AI Credit Underwriting (3.0)***

## 3.3 Document Flowchart Before AI Integration (Manual Process)

Prior to AI integration, Evermont Bank processed loan applications through physical paper folders, standalone Excel templates, and sequential handoffs across five organizational units, as illustrated in Figure 3.4. Mapping this legacy workflow reveals four critical internal control weaknesses under COSO SAS 78 and COBIT: (1) repeated manual data re-keying across disconnected terminals introduces clerical transposition errors; (2) visual collateral inspection lacks an automated query against historical bank pledges, allowing duplicate or forged deeds to pass unnoticed; (3) compliance clerks only sample a fraction of paper bank statement rows, failing to detect structured money laundering transfers; and (4) manual Excel calculation and narrative memo typing create multi-day underwriting bottlenecks without a centralized digital audit trail.

<img src="media/image4.png" style="width:6.3in;height:3.54529in" />

***Figure 3.4: Document Flowchart Before AI Integration – Legacy Manual Process and Control Weaknesses***

## 3.4 Document Flowchart After AI Integration (AI-Integrated Process)

The redesigned Document Flowchart after AI integration (Figure 3.5) restructures Evermont Bank’s workflow around the AI Loan Underwriting and Compliance Assistant while strictly preserving human accountability and COSO Segregation of Duties across five lanes. Upon digital upload, the COBIT input gate validates file schemas, hashes collateral identifiers, and masks PII before triggering parallel AI processing: OCR duplicate collateral detection against D1/D2, 100% bank statement cash-flow AML screening against D5, and deterministic ratio computation paired with RAG-grounded credit memo drafting from D4. Rather than performing clerical data entry, the Collateral Officer, AML Compliance Officer, and Credit Analyst review source-cited AI findings within segregated workspaces, after which the Authorizing Supervisor applies a cryptographic approval token to trigger three-way output reconciliation, automated General Ledger posting, and immutable audit logging. Table 3.2 summarizes the operational and control improvements achieved by this transformation.

<img src="media/image5.png" style="width:6.3in;height:3.54529in" />

***Figure 3.5: Document Flowchart After AI Integration – Automated Verification, RAG Underwriting, and Segregated Controls***

| **Process Dimension**            | **Before AI Integration (Manual Process)**                                    | **After AI Integration (AI-Integrated Process)**                                    | **Control & Efficiency Impact**                                                |
|----------------------------------|-------------------------------------------------------------------------------|-------------------------------------------------------------------------------------|--------------------------------------------------------------------------------|
| **Document Capture & Input**     | Paper folders and manual re-keying into standalone spreadsheets across desks. | Single digital upload with OCR parsing, PII masking, and COBIT input validation.    | Eliminates clerical transcription errors and redundant data entry.             |
| **Collateral Verification**      | Manual visual inspection of deeds; no check against historical bank pledges.  | Automated cross-document consistency check and SHA-256 query against 3NF registry.  | Prevents forged documents and duplicate collateral pledges.                    |
| **AML & Watchlist Screening**    | Manual portal lookups and partial visual sampling of paper bank statements.   | Automated 100% cash-flow structuring analysis and real-time PEP/sanctions matching. | Ensures full regulatory AML compliance and detects hidden structuring.         |
| **Credit Ratio & Memo Drafting** | Manual Excel calculation and multi-day typing of narrative credit memos.      | Deterministic Python ratio engine and RAG-grounded memo synthesis with citations.   | Cuts underwriting time from days to minutes while preventing AI hallucination. |
| **Authorization & Audit Trail**  | Sequential wet-ink signatures on paper files; fragmented audit visibility.    | Role-segregated digital sign-offs with append-only hash-chained audit logs.         | Enforces COSO SAS 78 Segregation of Duties and complete auditability.          |

# CHAPTER IV

# REA AND ERD DATABASE DESIGN (DETAILED DESIGN)

This chapter presents Phase 3 of the Systems Development Life Cycle (Detailed System Design – Data Modeling) for Evermont Bank’s AI Loan Underwriting and Compliance Assistant. In accordance with CPMK 4 and James A. Hall’s database design principles, this chapter models the semantic REA (Resources, Events, Agents) ontology, translates it into a Third Normal Form (3NF) Entity Relationship Diagram (ERD), defines the authoritative Data Dictionary, and specifies the four-tier hybrid storage architecture.

## 4.1 REA (Resources, Events, Agents) Data Modeling

The REA model conceptualizes Evermont Bank’s Loan Disbursement and AML Verification sub-cycle around Economic Resources, Economic and Control Events, and Participating Agents, as depicted in Figure 4.1. In a banking Expenditure and Credit Cycle, loan disbursement is an economic exchange in which the bank decreases its liquid Bank Cash Account (R1) today to establish a contractual Loan Receivable Facility (R2) secured by a Pledged Collateral Asset (R3), linked via economic duality (1,1 to 0,N) to subsequent Loan Repayment Events (E5) that replenish cash reserves. Because banking regulations and COSO controls prohibit fund release without prior verification, the causal event chain enforces mandatory prerequisite relationships: a Loan Application Event (E1) triggers one or more AML and Fraud Verification Events (E2, 1:N), which must be cleared before a Credit Underwriting and Authorization Event (E3, 1:1) can occur, which in turn is a mandatory prerequisite (1,1 to 0,1) for the Loan Disbursement Event (E4). Each event is linked to the external Customer (A1) and segregated internal bank officers (A2 through A5), ensuring at the conceptual model level that the Credit Analyst (A4) who evaluates E3 cannot act as the Authorizing Supervisor (A5) who approves it.

<img src="media/image6.png" style="width:6.3in;height:3.75882in" />

***Figure 4.1: REA (Resources, Events, Agents) Ontology Model and Cardinalities for Evermont Bank***

## 4.2 Entity Relationship Diagram (ERD) and Third Normal Form (3NF) Relational Schema

To implement the REA ontology as an anomaly-free relational database, the schema is normalized through First, Second, and Third Normal Form (3NF), as illustrated in the Entity Relationship Diagram (Figure 4.2). First Normal Form (1NF) eliminates repeating groups by isolating multi-valued collateral deeds and AML alerts into atomic rows within COLLATERAL_DOCUMENTS and AML_SCREENING_RESULTS. Second Normal Form (2NF) removes partial dependencies by extracting borrower identity attributes into CUSTOMERS and product lending rules into CREDIT_POLICIES_METADATA, ensuring all non-key attributes depend fully on their table’s primary key. Third Normal Form (3NF) eliminates transitive dependencies by separating staff authority limits into the EMPLOYEES master table, isolating supervisory sign-offs into CREDIT_APPROVALS, and separating immutable system logs into DIGITAL_AUDIT_LOGS. Referential integrity across the ten tables is enforced via Primary Key (PK) and Foreign Key (FK) constraints.

<img src="media/image7.png" style="width:6.3in;height:3.81048in" />

***Figure 4.2: Third Normal Form (3NF) Entity Relationship Diagram (ERD) Showing All 10 Normalized Tables***

## 4.3 Data Dictionary

The Data Dictionary (Table 4.1) defines the exact field specifications, domain constraints, and security classifications across the 3NF schema. Within Evermont Bank’s AIS, these attribute constraints directly enforce COBIT Application Input Controls (data typing, positive range bounds, and non-null checks) and COBIT Data Privacy Guardrails (identifying restricted PII fields that must be hashed with SHA-256 or tokenized before LLM prompt assembly).

| **Table & Field Name**                           | **Data Type & Size** | **Key / Constraint**   | **Security / PII Class** | **Functional & Control Description**                                                                              |
|--------------------------------------------------|----------------------|------------------------|--------------------------|-------------------------------------------------------------------------------------------------------------------|
| **CUSTOMERS.Customer_ID**                        | VARCHAR(16)          | PK, NOT NULL           | Internal ID              | Unique system identifier for the loan applicant (e.g., CUST-2026-0001).                                           |
| **CUSTOMERS.National_ID_Hash**                   | CHAR(64)             | UNIQUE, NOT NULL       | Restricted PII (SHA-256) | Cryptographic hash of borrower NIK/registration ID to prevent duplicate profiles without exposing raw PII to LLM. |
| **EMPLOYEES.Role_Code**                          | VARCHAR(20)          | ENUM, NOT NULL         | RBAC Control             | Assigns staff to ORIGINATION, COMPLIANCE, ANALYST, SUPERVISOR, or AUDITOR role.                                   |
| **EMPLOYEES.Approval_Limit_Amount**              | DECIMAL(18,2)        | NOT NULL, \>= 0        | Authorization Control    | Maximum loan principal an authorizing supervisor is permitted to approve.                                         |
| **LOAN_APPLICATIONS.Application_ID**             | VARCHAR(20)          | PK, NOT NULL           | Internal ID              | Unique transaction identifier for each credit application package.                                                |
| **LOAN_APPLICATIONS.Requested_Amount**           | DECIMAL(18,2)        | NOT NULL, \> 0         | Confidential Financial   | Principal loan amount requested by the borrower in IDR.                                                           |
| **COLLATERAL_DOCUMENTS.Document_ID**             | VARCHAR(20)          | PK, NOT NULL           | Internal ID              | Unique identifier for each uploaded collateral or financial document.                                             |
| **COLLATERAL_DOCUMENTS.Certificate_Serial_Hash** | CHAR(64)             | INDEX, NOT NULL        | Restricted Collateral    | SHA-256 hash of SHM/SHGB or BPKB serial number for cross-application duplicate pledge detection.                  |
| **COLLATERAL_DOCUMENTS.OCR_Confidence_Score**    | DECIMAL(5,2)         | CHECK (0..100)         | Operational Metric       | AI parser confidence percentage; scores \< 85.00% automatically trigger manual officer inspection.                |
| **COLLATERAL_DOCUMENTS.Duplicate_Pledge_Flag**   | BOOLEAN              | DEFAULT FALSE          | Control Flag             | True if Certificate_Serial_Hash matches an active encumbered collateral asset in D1.                              |
| **AML_SCREENING_RESULTS.AML_Check_ID**           | VARCHAR(20)          | PK, NOT NULL           | Internal ID              | Unique identifier for the AML and sanctions screening event.                                                      |
| **AML_SCREENING_RESULTS.AML_Risk_Score**         | DECIMAL(5,2)         | CHECK (0..100)         | Compliance Metric        | Composite risk score combining PEP/watchlist hits and cash-flow structuring anomalies.                            |
| **AML_SCREENING_RESULTS.Officer_Disposition**    | VARCHAR(20)          | ENUM (CLEARED/BLOCKED) | Mandatory Control        | Explicit compliance officer sign-off required before credit approval.                                             |
| **AI_UNDERWRITING.Assessment_ID**                | VARCHAR(20)          | PK, NOT NULL           | Internal ID              | Unique identifier for the AI credit underwriting evaluation record.                                               |
| **AI_UNDERWRITING.Computed_DSCR**                | DECIMAL(6,2)         | NOT NULL               | Financial Ratio          | Debt Service Coverage Ratio calculated deterministically in Python from verified cash flow.                       |
| **AI_UNDERWRITING.Computed_LTV**                 | DECIMAL(5,2)         | CHECK (0..100)         | Financial Ratio          | Loan-to-Value percentage comparing Requested_Amount against verified collateral Appraised_Value.                  |
| **AI_UNDERWRITING.Citation_JSON**                | JSONB                | NOT NULL               | AI Guardrail Data        | Structured JSON mapping every claim in the draft credit memo to source Document_ID and page numbers.              |
| **CREDIT_APPROVALS.Approval_ID**                 | VARCHAR(20)          | PK, NOT NULL           | Internal ID              | Unique identifier for the supervisory authorization record.                                                       |
| **CREDIT_APPROVALS.Supervisor_ID**               | VARCHAR(16)          | FK, NOT NULL           | SoD Control Check        | Employee_ID of approving supervisor; DB trigger enforces Supervisor_ID != Credit_Analyst_ID.                      |
| **CREDIT_APPROVALS.Digital_Signature_Token**     | VARCHAR(128)         | UNIQUE, NOT NULL       | Cryptographic Control    | Tamper-evident cryptographic hash binding approval decision, amount, and supervisor identity.                     |
| **LOAN_DISBURSEMENTS.Disbursement_ID**           | VARCHAR(20)          | PK, NOT NULL           | Internal ID              | Unique identifier for the executed loan disbursement transaction.                                                 |
| **LOAN_DISBURSEMENTS.GL_Journal_Ref_No**         | VARCHAR(24)          | UNIQUE, NOT NULL       | Accounting Trail         | General ledger journal voucher number linking sub-ledger disbursement to financial statements.                    |
| **DIGITAL_AUDIT_LOGS.Audit_Log_ID**              | BIGINT               | PK, AUTO_INC           | Immutable Audit          | Sequential append-only primary key for every system, AI, and human event.                                         |
| **DIGITAL_AUDIT_LOGS.Prompt_or_Action_Hash**     | CHAR(64)             | NOT NULL               | AI Governance            | SHA-256 fingerprint of exact system instruction, retrieved context, and user action for COBIT auditability.       |

## 4.4 Structured and Unstructured AI Storage Architecture

Because a banking AIS requires strict ACID transactional integrity for ledger balances alongside semantic comprehension of unstructured PDF financial statements and collateral deeds, Evermont Bank implements the Four-Tier Hybrid Storage Architecture illustrated in Figure 4.3. Tier 1 (PostgreSQL 3NF Relational Database) serves as the deterministic System of Record, storing transactional records, computed ratios, and enforcing foreign-key and Segregation of Duties triggers. Tier 2 (Unstructured Object Storage) stores raw PDF collateral deeds and bank statements in an AES-256 encrypted, Write-Once-Read-Many (WORM) bucket linked to Tier 1 via Object_Storage_URI and SHA-256 file hashes, feeding an OCR pipeline that extracts structured JSON and text chunks. Tier 3 (Vector Database & RAG Knowledge Base) indexes dense embeddings into two isolated namespaces: a static namespace for Evermont Bank’s Credit Policy Manuals and AML rules, and a dynamic borrower document namespace strictly filtered by WHERE Application_ID to prevent cross-customer data contamination. Finally, Tier 4 combines the COBIT PII Masking and Guardrail Gateway—which tokenizes borrower PII (\<BORROWER_01\>), strips demographic attributes, locks LLM inference at temperature 0.0, and validates Citation_JSON grounding—with the append-only Digital Audit Trail Store where UPDATE and DELETE privileges are permanently revoked.

<img src="media/image8.png" style="width:6.3in;height:3.44118in" />

***Figure 4.3: Four-Tier Hybrid Structured and Unstructured AI Storage Architecture at Evermont Bank***

# CHAPTER V

# COSO CONTROL MATRIX AND COBIT IT GOVERNANCE

This chapter presents the internal control and IT governance specifications (Phase 3 Control Specification and Phase 5 IT Controls & Audit Trail Specification of the SDLC) for the AI Loan Underwriting and Compliance Assistant at Evermont Bank. Grounded in James A. Hall’s Accounting Information Systems framework, it maps the COSO Internal Control Framework (SAS 78) and COBIT IT Governance standards directly into the web application’s permissions, validation rules, and Generative AI guardrails.

## 5.1 COSO Internal Control Matrix (SAS 78 Risk vs. Control Mapping)

Under the COSO framework (SAS 78), Evermont Bank’s web application integrates a disciplined control environment, continuous credit and AML risk assessment, unified information linking 3NF records to source documents, real-time supervisory monitoring dashboards, and the six physical and IT control activities defined by James A. Hall. Table 5.1 maps each of the six SAS 78 control activities to the specific operational risks in the Loan Disbursement and AML Verification sub-cycle, pairing organizational procedures with automated web application and database enforcement.

| **COSO Control Activity**                 | **Identified Sub-Cycle Risk**                                                                            | **Physical / Organizational Control**                                                        | **Automated IT / Web App Control**                                                                   | **DB Table & Field Enforcement**                                                |
|-------------------------------------------|----------------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------|
| **1. Transaction Authorization**          | Unauthorized or excessive loan disbursement; AI autonomously approving high-risk loans.                  | Tiered credit authority policy assigning approval thresholds by management rank.             | UI disables Approval button for non-supervisors; backend validates supervisor limit \>= loan amount. | CREDIT_APPROVALS.Digital_Signature_Token & EMPLOYEES.Approval_Limit_Amount      |
| **2. Segregation of Duties**              | Collusion or single-actor fraud where one officer originates, evaluates, and approves a fictitious loan. | Departmental separation between Origination, Compliance, Underwriting, and Credit Committee. | RBAC middleware restricts API endpoints by Role_Code; DB trigger blocks self-approval.               | EMPLOYEES.Role_Code & Trigger: Supervisor_ID != Credit_Analyst_ID               |
| **3. Supervision**                        | Unchecked clerical overrides of AML alerts or reliance on low-quality OCR document scans.                | Mandatory supervisory review of exception reports and analyst override justifications.       | Auto-escalation workflow when OCR_Confidence_Score \< 85% or AI recommendation is overridden.        | COLLATERAL_DOCUMENTS.OCR_Confidence_Score & Decision_Status = ESCALATED         |
| **4. Accounting Records & Audit Trail**   | Untraceable alterations to credit memos, deleted AML flags, or unrecorded disbursements.                 | Standardized pre-numbered voucher numbering and mandatory documentation retention.           | Append-only logging of every upload, prompt hash, citation, approval, and GL journal reference.      | DIGITAL_AUDIT_LOGS.Prompt_or_Action_Hash & LOAN_DISBURSEMENTS.GL_Journal_Ref_No |
| **5. Access Control (Direct & Indirect)** | Unauthorized staff viewing sensitive borrower files or extracting PII via prompt injection.              | Strict need-to-know data governance policy and periodic access privilege audits.             | MFA/RBAC session enforcement, PII masking gateway before LLM calls, and RAG tenant isolation.        | CUSTOMERS.National_ID_Hash & Vector_Namespace_URI filter by Application_ID      |
| **6. Independent Verification**           | Disbursement of funds against forged or double-pledged collateral or mismatched bank accounts.           | Independent compliance and back-office verification prior to fund release.                   | Automated SHA-256 duplicate collateral check and 3-way reconciliation before GL posting.             | COLLATERAL_DOCUMENTS.Duplicate_Pledge_Flag & Reconciliation_Status              |

## 5.2 Segregation of Duties (SoD) Analysis and Fraud Prevention Matrix

To prevent internal collusion, kickbacks, and fictitious loan disbursements when processes are consolidated into an AI-assisted web application, Evermont Bank separates transaction initiation/custody, compliance verification, underwriting evaluation, supervisory authorization, and audit monitoring across mutually exclusive Role_Code permissions. As defined in Table 5.2, the AI Copilot Engine is strictly confined to parsing, scoring, and drafting recommendations—possessing zero permission to clear AML alerts, verify underwriting packages, or authorize fund releases.

| **System Module / Workflow Action**          | **Loan Ops Officer (ORIGINATION)** | **AML Officer (COMPLIANCE)** | **Credit Analyst (ANALYST)** | **Credit Supervisor (SUPERVISOR)** | **AI Copilot Engine / Internal Audit** |
|----------------------------------------------|------------------------------------|------------------------------|------------------------------|------------------------------------|----------------------------------------|
| **1. Upload Application & Collateral Files** | CREATE / EDIT                      | VIEW ONLY                    | VIEW ONLY                    | VIEW ONLY                          | AI: PARSE / Audit: VIEW                |
| **2. Collateral Fraud & Duplicate Check**    | VERIFY PHYSICAL                    | VIEW ONLY                    | VIEW ONLY                    | VIEW ONLY                          | AI: AUTO-FLAG / Audit: VIEW            |
| **3. AML Watchlist & Cash-Flow Disposition** | NO ACCESS                          | DISPOSITION / CLEAR          | VIEW STATUS                  | VIEW / ESCALATE                    | AI: SCORE / Audit: VIEW                |
| **4. Financial Ratio & RAG Credit Memo**     | NO ACCESS                          | NO ACCESS                    | REVIEW & SIGN-OFF            | VIEW & OVERRIDE                    | AI: DRAFT / Audit: VIEW                |
| **5. Final Credit Approval / Rejection**     | NO ACCESS                          | NO ACCESS                    | NO ACCESS                    | AUTHORIZE (TOKEN)                  | AI: NONE / Audit: VIEW                 |
| **6. Disbursement & GL Journal Posting**     | INITIATE RELEASE                   | NO ACCESS                    | NO ACCESS                    | VIEW RECONCILIATION                | SYSTEM: AUTO-POST / Audit: VIEW        |
| **7. Digital Audit Trail Log Inspection**    | NO ACCESS                          | VIEW OWN LOGS                | VIEW OWN LOGS                | VIEW TEAM LOGS                     | AI: APPEND / Audit: FULL VIEW          |

Combining the RBAC matrix in Table 5.2 with automated AI cross-verification blocks three major banking fraud schemes: (1) Double-Pledged Collateral Fraud is blocked by hashing every uploaded SHM/BPKB serial number into Certificate_Serial_Hash and querying historical records to trigger Duplicate_Pledge_Flag = TRUE; (2) Financial Statement Ratio Inflation is blocked by cross-checking accrued income statement revenue against six-month bank statement cash inflows (flagging variances \> 10%); and (3) Nominee Structuring (AML Fraud) is blocked by scanning 100% of bank statement rows for circular round-trip transfers or sub-threshold structuring patterns.

## 5.3 COBIT Application Controls (Input, Processing, and Output Controls)

In accordance with the COBIT framework, automated application controls are embedded across the web application’s Input, Processing, and Output stages to guarantee transaction completeness, mathematical accuracy, and valid authorization. Input controls validate field ranges, document completeness, OCR readability (\>= 85.00%), and prompt-injection safety at the intake gate. Processing controls delegate all ratio mathematics (DSCR, LTV, DTI, and balance-sheet identity checks) to deterministic Python modules rather than probabilistic LLM prediction, while database triggers enforce sequential state gates. Output controls verify that every AI assertion carries a valid JSON source citation and execute an automated three-way reconciliation prior to General Ledger posting. Table 5.3 details these technical validation rules.

| **Control Category**   | **Specific Control Name**         | **Technical Validation Rule in Web App**                                                         | **Exception Handling Behavior**                                            | **Target DB / System Layer**              |
|------------------------|-----------------------------------|--------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------|-------------------------------------------|
| **Input Control**      | Schema & Range Validation         | Validates numeric bounds (Requested_Amount \> 0), tenor limits, and checksums on ID fields.      | Blocks form submission and highlights invalid input field in UI.           | Frontend Form & API Intake Gateway        |
| **Input Control**      | OCR Readability & Hash Gate       | Computes SHA-256 file hash and verifies OCR_Confidence_Score \>= 85.00%.                         | Flags document as UNREADABLE and routes to manual verification queue.      | COLLATERAL_DOCUMENTS Table & Tier 2 Store |
| **Input Control**      | Prompt Injection Filter           | Scans extracted text for adversarial override phrases before building LLM prompt.                | Quarantines suspicious file and logs security alert in DIGITAL_AUDIT_LOGS. | Tier 4 PII & Guardrail Gateway            |
| **Processing Control** | Deterministic Math Engine         | Executes DSCR, LTV, DTI, and balance-sheet check (A = L + E) in Python code, not LLM.            | Halts underwriting if financial statement balance check fails.             | Sub-Process 3.1 Calculation Module        |
| **Processing Control** | Sequential State-Gate Lock        | Database foreign-key and status check requiring AML CLEARED before Approval.                     | Rejects API call attempting out-of-sequence approval or disbursement.      | PostgreSQL 3NF Triggers & Backend API     |
| **Output Control**     | Citation Grounding Verifier       | Validates that every claim in RAG_Credit_Memo_Text maps to a valid Document_ID in Citation_JSON. | Strips unverified text and sets Guardrail_Pass_Flag = FALSE.               | AI_UNDERWRITING_ASSESSMENTS Table         |
| **Output Control**     | 3-Way Disbursement Reconciliation | Matches Approved_Principal_Amount == Disbursed_Amount and verified Borrower Account.             | Blocks fund transfer and flags Reconciliation_Status = EXCEPTION.          | LOAN_DISBURSEMENTS & Core Banking GL      |

## 5.4 COBIT IT Security, Digital Audit Trail, and Generative AI Guardrails

To mitigate the technological risks specific to Generative AI while satisfying COBIT infrastructure governance, Evermont Bank enforces three AI guardrails alongside hardened operating system, database, and network controls. First, the Anti-Hallucination Guardrail locks inference temperature at 0.0, restricts the LLM strictly to retrieved RAG chunks from Data Stores D2 and D4, and runs a post-generation Natural Language Inference (NLI) check on Citation_JSON. Second, the Anti-Bias Guardrail strips demographic attributes (gender, religion, ethnicity, marital status) prior to prompt assembly so credit scoring relies exclusively on objective financial ratios and credit bureau grades. Third, the Anti-Data Leak Guardrail tokenizes borrower PII (\<BORROWER_01\>), enforces zero-data-retention enterprise API endpoints, and scopes vector retrieval with mandatory WHERE Application_ID filters. All human and AI events are permanently chained using SHA-256 hashes inside the append-only DIGITAL_AUDIT_LOGS table, as summarized in Table 5.4.

| **Governance Domain**             | **Specific Risk Addressed**                                                                 | **Technical Guardrail / COBIT Control Mechanism**                                                  | **Verification & Monitoring Method**                                                     | **System / DB Enforcement Point**                |
|-----------------------------------|---------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------|--------------------------------------------------|
| **Gen AI: Anti-Hallucination**    | LLM fabricates credit policy rules, financial figures, or nonexistent collateral facts.     | Temperature = 0.0; strict RAG context confinement; mandatory JSON source citation check.           | Automated NLI citation verifier rejects ungrounded claims (Guardrail_Pass_Flag = FALSE). | Sub-Process 3.3 & AI_UNDERWRITING.Citation_JSON  |
| **Gen AI: Anti-Bias & Fairness**  | Discriminatory credit scoring based on gender, religion, ethnicity, or personal background. | Pre-inference demographic attribute stripping; underwriting grounded strictly in DSCR/LTV/DTI.     | Quarterly statistical parity audit across approved/rejected demographic cohorts.         | Tier 4 Pre-Processing Prompt Builder             |
| **Gen AI: Anti-Data Leak**        | Exposure of borrower PII to external LLMs or cross-customer RAG data contamination.         | Bidirectional PII tokenization (\<BORROWER_01\>), zero-retention API, and App_ID vector filtering. | Automated DLP (Data Loss Prevention) regex scan on all outbound prompts and responses.   | Tier 3 Vector Namespace & Tier 4 PII Gateway     |
| **COBIT: Database & OS Security** | Unauthorized DBA tampering, credential theft, or breach of stored collateral documents.     | AES-256 encryption at rest, SHA-256 PII hashing, WORM object storage, hardened OS containers.      | Continuous SIEM log monitoring and automated file hash integrity verification.           | PostgreSQL 3NF Cluster & Encrypted S3 WORM Store |
| **COBIT: Network Security**       | Man-in-the-middle interception, API abuse, or service downtime during loan processing.      | mTLS 1.3 encryption in transit, private VPC subnet isolation, WAF, and API rate limiting.          | Uptime health checks, penetration testing, and automated firewall intrusion alerts.      | API Gateway & Enterprise VPC Network             |
| **COBIT: Digital Audit Trail**    | Repudiation of credit approvals or covert deletion of AML/fraud warning logs.               | Append-only DIGITAL_AUDIT_LOGS table with revoked UPDATE/DELETE rights and SHA-256 hash chaining.  | Internal Audit hash-chain integrity verification and full prompt-to-GL traceability.     | DIGITAL_AUDIT_LOGS (Prompt_or_Action_Hash)       |
