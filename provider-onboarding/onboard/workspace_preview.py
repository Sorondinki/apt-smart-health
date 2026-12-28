"""Founder-only static simulations of role screens. Never query operational models."""
from django.http import Http404,HttpResponseForbidden
from django.shortcuts import render,redirect
from django.views.decorators.http import require_GET
from .views import office_allowed

def card(title,summary,details=(),controls=(),link=None,label=None):
    return dict(title=title,summary=summary,details=details,controls=controls,link=link,label=label or 'Open sample →')

def page(group,title,role,summary,contents,policy,metrics=()):
    return dict(group=group,title=title,role=role,summary=summary,cards=contents,policy=policy,metrics=metrics)

# All examples are deliberately handcrafted and use generic DEMO identifiers.
# No query, request-controlled fixture, model ID, live URL or account impersonation.
PAGES={
'management':page('Offices','APT Managing Director · Executive workspace','APT employee Managing Director','Corporate-level operations for APT staff; distinct from hospital leadership.',[
    card('Office operations','Coordinate internal staff and approved provider support.',controls=('Open assigned team tasks','Schedule operations meeting')),
    card('Provider administration','Support independently verified providers without seeing their clinical records.',controls=('Review onboarding status',),link='facility'),
    card('Staff and agents','Manage delegated internal work, according to permission.',link='team'),
], 'APT MD does not inherit Founder powers or become a hospital Medical Director. Clinical data remains restricted to its authorised healthcare participants.'),
'facility':page('Facility operations','Medical Director · Executive workspace','Hospital CMD / Medical Director / clinic In-Charge','DEMO Health Facility · independently verified representative and Authenticator.',[
    card('Private communications','Coordinate the facility team through secure operations meetings.',controls=('Open communications',)),
    card('Subscription & provider profile','Manage the institution-specific quotation and profile.',link='billing'),
    card('Facility team','Register authorised administrative, reception, clinical and support staff privately.',link='team',label='Team register preview →'),
    card('Branches & departments','Maintain this institution’s organisation and installed beds.',link='wards',label='Ward directory preview →'),
    card('Ward management','Allocate ward staff and review recorded occupancy; no patient identity on leadership register.',link='wards'),
    card('Patient arrivals','Check in accepted, consented in-person appointments.',link='reception'),
    card('Hospital clinician roster','Link independently verified doctors and manage reception appointments.',controls=('Invite clinician','Reception appointments'),link='doctor'),
    card('Facility verification','Review current certificates and representative authority.',controls=('KYC / KYB',),link='provider-settings'),
    card('Medical invoices','Manage consented medical billing separately from subscription payments.',link='finance'),
], 'A facility account coordinates its own institution. The clinical treating role is separate. No patient medical record is available to the Founder or facility executive by default.'),
'wards':page('Facility operations','Branches, departments & ward management','Verified facility leadership / administrator','DEMO Health Facility · branches and departments, installed bed capacity and recorded allocations.',[
    card('Branch register','Demo Main Branch',('Demo service location','3 active departments'),('Register a branch','Edit branch','Archive / restore')),
    card('Departments & wards','Demo General Ward',('2 recorded occupied · 8 unallocated · 10 installed beds','Capacity requires physical confirmation.'),('Register department / ward','Edit installed beds')),
    card('Assign ward staff','Demo Nursing Member A · General Ward',('Existing active nursing-role assignment',),('Assign nursing member','Remove ward access'),link='nurse'),
    card('Exceptional bed reconciliation','Bed allocation can be released only after a real signed clinician discharge/transfer was documented offline and patient left the bed.',controls=('Record documented bed release',)),
], 'The facility cannot archive an occupied ward or reduce installed beds below active bed assignment. This is not clinical advice or guaranteed bed availability.',metrics=(('Branches','1'),('Departments','3'),('Installed beds','10'),('Recorded occupied','2'))),
'reception':page('Facility operations',"Today's accepted appointments",'Facility reception / authorised facility administrator','Patients who arrive for accepted, consented, in-person appointments only.',[
    card('DEMO Patient A','DEMO Doctor A · 10:00 WAT',('Accepted appointment · not yet checked in',),('Check in on arrival',)),
    card('DEMO Patient B','DEMO Doctor A · 10:30 WAT',('Checked in',),('No repeat check-in',),link='admissions'),
], 'Reception sees only limited appointment logistics. A check-in does not admit a patient, diagnose illness or grant private medical record access.'),
'nurse':page('Facility operations','Nurse station','Active assigned nursing team member','DEMO Health Facility · current patient consent, ward assignment and Authenticator.',[
    card('DEMO Patient A','Demo Main Branch · General Ward · Bed 02',('Treating clinician: DEMO Doctor A','Admitted: illustrative date · 11:15 WAT'),('Coordination display only',)),
], 'The station shows only minimum ward logistics for active, directly assigned and patient-authorised visits. Nursing-role assignment is not an independent practising licence. No diagnosis, prescriptions or discharge controls.'),
'doctor':page('Clinical care','Your clinical workspace','Verified independent clinician','DEMO Doctor A · Authenticator verified · credential review recorded.',[
    card('Professional profile','Provider onboarding: Approved · professional licence: Verified',controls=('Professional credentials','KYC / KYB'),link='provider-settings'),
    card('Appointment availability','Create published half-hour slots and close eligible slots.',link='doctor-schedule'),
    card('Consultation appointments','DEMO Patient A · 10:00 WAT · in-person appointment',('Requested appointment',),('Accept','Decline')),
    card('Accepted appointment','DEMO Patient B · 10:30 WAT · approved facility',('Clinical record access requires patient consent.',),('Mark complete','Cancel upcoming appointment','Join video when eligible')),
    card('My facility visits','Coordinate inpatient visits and clinician-authorised discharge.',link='admissions'),
], 'Only independently verified treating clinicians may make medical decisions. This mock does not display clinical notes or open a call.'),
'doctor-schedule':page('Clinical care','My appointment availability','Verified clinician','DEMO Doctor A · All example times are WAT.',[
    card('Publish appointment times','First slot date/time: demo date 09:00 · number of half-hour slots: 3',controls=('Publish availability',)),
    card('Upcoming slot · 09:00 WAT','Open for requests',controls=('Close slot',)),
    card('Upcoming slot · 09:30 WAT','Reserved / requested',controls=('Reserved — unavailable',)),
    card('Upcoming slot · 10:00 WAT','Closed',controls=('Availability closed',)),
], 'A requested or accepted appointment blocks another booking for that clinician and time. Dates and statuses here are fictional.'),
'admissions':page('Clinical care','My facility visits','Verified treating clinician','Record your own consented patient admissions and clinician-authorised discharge.',[
    card('DEMO Patient A · Checked in','DEMO Health Facility · Ward coordination permission granted',('Select active ward: Demo General Ward','Select bed within physical capacity','Choose active assigned nursing role'),('Confirm and record admission',)),
    card('DEMO Patient B · Admitted','Demo General Ward · Bed 02 · DEMO Nursing Member A',('Only the treating clinician makes clinical decisions.',),('Reassign nursing coordination','Record discharge')),
    card('Ward capacity','2 recorded occupied out of 10 installed beds',link='wards'),
], 'Check-in, independent treating clinician verification, patient permission, and active facility affiliation are required. No patient is admitted or discharged in preview.'),
'patient':page('Clinical care','Welcome, DEMO Patient A','Patient','Private patient workspace example with a chosen provider.',[
    card('Preferred healthcare provider','DEMO Health Facility · demo town',controls=('Change preferred provider',),link='provider-portal'),
    card('Consultation appointments','DEMO Doctor A · Accepted · 10:00 WAT',('Appointment availability derives from the clinician’s published schedule.',),('Cancel request','Private clinical record','Join video when eligible'),link='doctor-schedule'),
    card('Ward coordination permission','Private consent for the selected appointment.',controls=('Grant permission','Withdraw permission'),link='admissions'),
    card('Medical billing','Patient approves eligible invoice sources and views actual bills and receipts.',link='invoice'),
], 'Patients control their own appointment and sharing permissions. Registration preference alone gives no provider access to medical information.'),
'lab-pharmacy':page('Clinical services','Assigned clinical requests','Verified laboratory / pharmacy professional','Patient-authorised, individually assigned clinical requests only.',[
    card('Laboratory workspace','Review requests assigned to an independently verified laboratory professional.',link='lab'),
    card('Pharmacy workspace','Review requests assigned to an independently verified pharmacy professional.',link='pharmacy'),
], 'No clinician order, result, medical prescription, patient record or dispensing instruction can be created in preview.'),
'lab':page('Clinical services','Assigned clinical requests · Laboratory','Verified laboratory professional','DEMO Laboratory · Authenticator and current practising credentials.',[
    card('Laboratory request · DEMO Patient A','From DEMO Doctor A · patient permission recorded · Pending',controls=('Review assigned request','Return to workspace')),
    card('Professional licence','Independent credential review must precede service access.',controls=('Submit professional evidence',)),
], 'Only the individually assigned patient-authorised request is available to the live laboratory role. No request content or results are displayed in this preview.'),
'pharmacy':page('Clinical services','Assigned clinical requests · Pharmacy','Verified pharmacy professional','DEMO Pharmacy · Authenticator and current practising credentials.',[
    card('Pharmacy referral · DEMO Patient B','From DEMO Doctor B · patient permission recorded · Pending',controls=('Review assigned request','Return to workspace')),
    card('Professional licence','Independent credential review must precede service access.',controls=('Submit professional evidence',)),
], 'Only assigned, patient-authorised referrals go to a verified professional; no prescriptions or clinical data are reproduced here.'),
'finance':page('Finance & commerce','DEMO Health Facility · Finance','Authorised facility finance','Issue itemised medical bills only from consented eligible care sources; record verified receipts separately from APT software billing.',[
    card('Authorised care sources','DEMO Patient A · Completed appointment',('Billing permission recorded in this fictional example.',),('Issue itemised invoice',),link='invoice'),
    card('Medical invoice history','DEMO Patient B · SAMPLE NGN 10,000',('Sample receipt NGN 4,000 · Sample balance NGN 6,000',),('Record actual receipt','Void invoice'),link='invoice',label='Printable invoice preview →'),
], 'This displays sample numbers, not revenue, verified payments or receivables. No payment processing or patient information access is granted.',metrics=(('Sample invoices','2'),('Sample receipts','₦4,000'),('Sample receipts · 30 days','₦4,000'),('Sample outstanding','₦6,000'))),
'invoice':page('Finance & commerce','Printable medical invoice & receipts','Finance / authorised patient','Example only — not payable, not a valid financial or medical document.',[], 'All sample figures below are fabricated and carry no accounting value.'),
'provider-portal':page('Provider portals','DEMO Health Facility','Public provider profile','Dedicated provider page example · demo town.',[
    card('About this practice','Public, independently verified listing information only.',('Example institution: Hospital','Example location: DEMO Town'),('Create patient account (example)',)),
    card('Verified clinicians','DEMO Doctor A · Demo specialty',('Published availability: sample only',),('Request appointment',),link='patient'),
    card('Provider publication settings','Manage the listing and preview the automatic provider address.',link='provider-settings'),
], 'Only independently verified providers who choose publication are visible. This example is not a real institution, endorsement or operational URL.'),
'provider-settings':page('Provider portals','Public provider portal settings','Verified provider representative','DEMO Health Facility · automatically reserved unique provider page.',[
    card('Publication settings','Example path: /providers/demo-health-facility',('Example subdomain: demo-health-facility.hospital.example.invalid','Private / verified publication status controls actual public appearance.'),('Publish listing','Save public listing'),link='provider-portal'),
    card('Credential verification','Independent identity, authority and professional evidence checked before publication.',controls=('Complete verification','Request sponsored placement')),
], 'The hostname and path shown here are illustration text, not live addresses. Listing does not grant a clinical licence or patient-data access.'),
'billing':page('Finance & commerce','DEMO Health Facility · Subscription','Verified provider representative','APT software operations subscription example, not patient-care payment.',[
    card('Your current subscription','No current verified paid subscription.',('Existing records and accepted appointments are not erased for subscription status.',)),
    card('Starter / Essential','Request quote · illustrative provider package',controls=('Request quotation',)),
    card('Professional / Growth','Request quote · illustrative provider package',controls=('Request quotation',)),
    card('Enterprise / Premium','Request quote · illustrative provider package',controls=('Request quotation',)),
    card('Subscription quotations & confirmed payments','No verified payment in demo.',controls=('Accept quotation','Cancel request')),
], 'Prices and payments are not inferred. APT sets published software rates; actual payment verification follows approved procedures.',metrics=(('Active additional team · sample','4'),('Clinician affiliations · sample','2'),('Service activity · sample','12'))),
'team':page('Offices','DEMO Health Facility · Team register','Verified facility administrator','Register authorised staff through invitation and staff status controls.',[
    card('Register by secure invitation','Name: DEMO Staff A · Email: fictional@example.invalid · role selection',controls=('Set role','Send secure invitation')),
    card('Staff directory','DEMO Reception A · Reception · Active',controls=('Suspend','Archive')),
    card('Staff directory','DEMO Nurse A · Nursing · Active',controls=('Suspend','Archive'),link='nurse'),
    card('Invitation register','DEMO Trainee A · Reception · Pending',controls=('Cancel invitation',)),
], 'This shows the institution’s own team register. It cannot invite, suspend, alter role, sign in to a real account, or send email.'),
}
GROUPS=('Offices','Facility operations','Clinical care','Clinical services','Finance & commerce','Provider portals')

@require_GET
def preview(request,slug=None):
    if not request.user.is_authenticated:
        return redirect('login')
    if not office_allowed(request):
        return HttpResponseForbidden('Founder account and verified Authenticator required for Workspace Preview.')
    if slug is not None and slug not in PAGES:raise Http404
    index=[(group,[(key,data) for key,data in PAGES.items() if data['group']==group]) for group in GROUPS]
    return render(request,'workspace_preview.html',dict(preview=PAGES.get(slug),slug=slug,index=index,office_link=True))
