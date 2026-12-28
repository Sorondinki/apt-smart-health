"""Public role-specific pathways; private views retain their own access checks."""
from django.conf import settings
from django.http import Http404
from django.shortcuts import render
from django.views.decorators.http import require_GET
from .views import office_allowed, workspace_url
from .care import provider_intake, patient_intake, clinical_open

# These are service/workspace links, not a grant of permissions.
SERVICES = {
    'telemedicine': ('VC','Patient & doctor telemedicine','Find a verified clinician, see published availability and request an appointment.', [
        ('Find a doctor','Browse the verified practitioner directory.','/patient/#directory'),
        ('Patient appointments','Review your own requests and accepted appointments.','/patient/dashboard/'),
        ('Doctor schedule','Verified doctors use their account and Authenticator to publish availability.','/doctor/schedule/'),
        ('Private video visits','An accepted appointment, consent and enabled clinical video access are required.','/patient/dashboard/'),
    ], 'The platform is not an emergency service. Patients should seek local emergency care when needed.'),
    'facility-operations': ('H+','Hospital & clinic operations','A private workspace for verified facilities and their authorised staff.', [
        ('Branches, departments and wards','Maintain your own facility directory and installed physical-bed counts.','/facility/directory/'),
        ('Clinician roster','Link independently verified doctors to your facility.','/facility/clinicians/'),
        ('Reception appointments','Coordinate patient-authorised scheduling details.','/facility/appointments/'),
        ('Reception check-in','Check in accepted, consented in-person appointments.','/facility/reception/'),
        ('Ward management','Review actual bed occupancy and assign ward staff.','/facility/ward-management/'),
        ('Doctor admission register','The verified treating clinician records admission and discharge.','/doctor/inpatient/'),
        ('Facility team','Manage authorised staff and operations access.','/operations/team/'),
    ], 'Ward availability reflects recorded physical bed occupancy, not a medical determination or guarantee of admission. Clinical information remains restricted to its authorised participants.'),
    'laboratory-pharmacy': ('RX','Laboratory & pharmacy','Patient-authorised clinical orders and referral responses by verified professionals.', [
        ('Laboratory pathway','Register an authorised laboratory representative and submit credentials.','/pathways/lab/'),
        ('Pharmacy pathway','Register an authorised pharmacy representative and submit credentials.','/pathways/pharmacy/'),
        ('Professional verification','Individually verified practising credentials are required.','/provider/evidence/professional-licence/'),
        ('Assigned requests','Review only the assigned, patient-authorised requests.','/clinical/service/inbox/'),
    ], 'The platform does not prescribe, diagnose or dispense. Only licensed professionals may deliver those services.'),
    'nursing-triage': ('NR','Nursing & triage','Authorised ward nursing teams coordinate assigned patient logistics. Clinical assessment remains the responsibility of verified practitioners.', [
        ('Facility team','A verified institution can invite authorised team members.','/operations/team/'),
        ('Team workspace','Sign in to access your assigned operational functions.','/operations/workspace/'),
        ('Nurse Station','Review only assigned ward visits with current patient permission.','/facility/nurse-station/'),
    ], 'This page does not perform triage. Seek qualified local medical care if urgent.'),
    'patient-records': ('EHR','Patient records','Private clinician-authored appointment records under explicit patient permission.', [
        ('My records','Patients can review records through their own account and Authenticator.','/clinical/history/'),
        ('My appointments','Access eligible appointment-linked records from the patient dashboard.','/patient/dashboard/'),
        ('Doctor workspace','Treating doctors use their verified account to manage consented records.','/doctor/dashboard/'),
    ], 'No provider enrolment, paid listing or platform administration role grants access to private medical information.'),
    'finance-billing': ('FIN','Finance & billing','Keep healthcare invoices and documented patient payments separate from APT software subscriptions.', [
        ('Subscription plans','Compare the applicable software plans.','/plans/'),
        ('Provider subscriptions','Manage your institution or practice software quotations and subscriptions.','/provider/billing/'),
        ('Healthcare finance','Prepare authorised patient invoices and record verified manual payments.','/facility/finance/'),
        ('My patient bills','Review your own invoices, documented payments and receipts.','/patient/billing/'),
        ('Provider workspace','View your account and verification status.','/workspace/'),
    ], 'Document only actual payments received by the healthcare provider. This is not a payment gateway or a clinical decision tool.'),
}
PATHWAYS = {
    'doctor': ('MD','Private Doctor','Independent practitioners and individual medical practices.',[
        'Verify your registered practice and representative profile.','Submit current professional evidence for independent review.','After clinical approval and Authenticator verification, manage appointments and consented patient records.']),
    'hospital': ('H+','Hospital','Hospitals and multidisciplinary healthcare facilities.',[
        'Choose the institution category and authorised representative designation.','Complete independently reviewed organisation and professional evidence.','Verified facilities can maintain branches, departments, authorised staff, affiliated clinicians, reception check-in, ward occupancy and patient billing.']),
    'clinic': ('CL','Clinic','Outpatient and community health centres.',[
        'Register your institution and authorised clinic representative.','Complete independent verification before accessing facility functions.','Manage your own authorised staff, branches, departments, linked clinicians, reception and billing.']),
    'lab': ('LAB','Laboratory','Diagnostic laboratories and testing facilities.',[
        'Register the authorised organisation representative.','Complete the organisation and individual professional checks.','Receive only requests assigned to verified professionals and authorised by the patient.']),
    'pharmacy': ('RX','Pharmacy','Pharmacy and medication service providers.',[
        'Register the authorised pharmacy representative.','Complete independent organisation and practising-licence checks.','Access only assigned patient-authorised requests after individual verification.']),
    'partner': ('IT','Health Technology Partner','Organisations exploring authorised health technology partnerships.',[
        'Register your authorised company representative.','Provide appropriate evidence for the non-clinical partnership review.','Manage your profile and applicable software subscription options.']),
}

@require_GET
def service(request,slug):
    item=SERVICES.get(slug)
    if not item:raise Http404
    icon,title,intro,links,note=item
    return render(request,'service_detail.html',dict(icon=icon,title=title,intro=intro,links=links,note=note,office_link=office_allowed(request),workspace_url=workspace_url(request),is_pathway=False,clinical=clinical_open(),service_slug=slug))

@require_GET
def pathway(request,slug):
    item=PATHWAYS.get(slug)
    if not item:raise Http404
    icon,title,intro,steps=item
    return render(request,'service_detail.html',dict(icon=icon,title=title,intro=intro,steps=steps,role=slug,signups_open=provider_intake(),office_link=office_allowed(request),workspace_url=workspace_url(request),is_pathway=True))

def access_required(request,kind):
    """A styled 403, not a new entitlement. Only show choices for the user's actual role."""
    if kind=='facility':
        title='Facility workspace access'
        description='Only an independently verified hospital or clinic account, or an authorised member of its facility team, can open this private directory. Authenticator verification is required.'
        from .operations import facility_for,member_for
        facility=facility_for(request.user); member=member_for(request.user)
        eligible=bool(facility and facility.role in ('hospital','clinic') or member and member.provider_id and member.provider.role in ('hospital','clinic'))
        mfa_url='/operations/mfa/'
        info_url='/services/facility-operations/'
    elif kind=='doctor':
        title='Doctor schedule access'
        description='Only an independently verified clinician with current practising credentials and a verified Authenticator can publish their appointment schedule.'
        from .care import doctor_for,doctor_valid
        eligible=doctor_valid(doctor_for(request))
        mfa_url='/doctor/mfa/'
        info_url='/services/telemedicine/'
    else:
        raise ValueError('Unknown access category')
    founder=office_allowed(request)
    preview_url='/office/workspace-preview/'+('facility' if kind=='facility' else 'doctor-schedule')+'/'
    return render(request,'access_required.html',dict(preview_url=preview_url,title=title,description=description,office_link=founder,founder=founder,eligible=bool(eligible and not request.user.is_verified()),mfa_url=mfa_url,info_url=info_url,workspace_url=workspace_url(request)),status=403)
