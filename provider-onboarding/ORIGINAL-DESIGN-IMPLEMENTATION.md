# Smart Health: original 42-page Hospital Management design
Source: founder-supplied Hospital Management.pdf, reviewed in full. The prior React examples had static demonstration names, metrics, browser-only storage, and client-side administrator gates. These are specifications, not trusted account records or credentials. No example names, passwords, affiliations or transactions are imported.

## Reconciled product scope
| Original capability | Current implementation status |
|---|---|
| Single secure founder/MD access | Unified server authentication, exact owner role and MFA; Office now includes executive dashboard and actual database counts. |
| MD Office, official agents and APT staff | Owner-only email invitations; recipient sets password and MFA; actual DB directory, suspension, reversible archive, restoration and audit. |
| Register hospitals, clinics and private consultants | Six provider paths, email verification and owner-issued invitations, independent KYC/KYB with encrypted certificate documents and licence expiry. |
| Hospital branch / team register | Verified facility administrator can invite role-scoped reception, nursing, doctor staff, pharmacy, lab, finance and facility administrators. Operations accounts do not automatically provide clinical licences. Physical branch entities and cross-facility membership are future additions. |
| Patient portal, doctor one-to-one consultations | Separate patient registration, privately verified treating clinician, appointment acceptance and account-bound rooms. Cross-device audiovisual operation still requires an actual network test. |
| MD and agents individual calls | Account-bound two-person operations invitations, acceptance/consent, MFA and private WebRTC. Facility team scope is checked on every call event. |
| MD/agent/provider executive conference | Actual three-participant peer-to-peer mesh signalling, pair-addressed ICE/SDP, participant acceptance, explicit consent, per-participant epochs, TURN credentials and expiry. Current VPS limits one executive conference, up to three people. Tested auth/signalling, not confirmed real-world audio/video. Larger conferences require measured SFU capacity and load testing. |
| Doctor interdepartment conference | Future: one identified patient and specifically authorised clinicians/care team, explicit consent and clinically appropriate sharing; group education is a separate opt-in event. No automatic disclosure to all patients or APT administrators. |
| Pharmacy / lab, admissions, EHR | Staff role foundation exists; actual clinical orders, result review and secure EHR/admission records require role scoped clinical workflow and privacy/retention review. No simulated drug prescriptions or lab results. |
| Financial reports, invoices and subscriptions | Not yet connected; dedicated provider billing and invoice ledger before any live collection. No invented transactions or current financial figures. |

## Security & operation
APT supplies software, not clinical care. MD controls partner onboarding, operational accounts and service configuration, not private patient medical content. A licence check by APT does not replace government/regulator authority. Staff invitations never include a password, and auth is verified on the server (not localStorage). Account suspension immediately blocks operations routes and signalling; archive is reversible. Record counts are real database queries. Role scope is enforced on both GET and POST. MFA setup is private; never share seed screenshots. Do not reuse hardcoded credentials from old design.
