from django.urls import path
from . import views as v
from . import consultation as c
from . import care as h
urlpatterns=[path('',v.home,name='home'),path('privacy/',v.privacy),path('register/',v.apply,name='register'),path('verify/',v.verify),path('login/',v.signin,name='login'),path('workspace/',v.workspace,name='workspace'),path('office/login/',v.office_login,name='office_login'),path('office/mfa/',v.office_mfa,name='office_mfa'),path('office/',v.office,name='office'),path('office/review/<int:pk>/',v.review),path('logout/',v.signout),path('forgot/',v.forgot),path('reset/',v.reset),path('healthz',v.health),path('health.css',v.css)]

urlpatterns += [path('patient/',h.patient,name='patient'),path('consultation/pilot/',c.join,name='consult_join'),path('consultation/room/',c.room,name='consult_room'),path('consultation/events/',c.events,name='consult_events'),path('consultation/signal/',c.signal,name='consult_signal'),path('office/consultation/create/',c.create,name='consult_create'),path('consultation.js',c.js)]

urlpatterns += [path('patient/register/',h.register,name='patient_register'),path('patient/verify/',h.verify,name='patient_verify'),path('patient/dashboard/',h.dashboard,name='patient_dashboard'),path('doctor/dashboard/',h.doctor_dashboard,name='doctor_dashboard'),path('doctor/mfa/',h.doctor_mfa,name='doctor_mfa'),path('doctor/credentials/',h.credential,name='doctor_credentials'),path('appointment/request/<int:pk>/',h.booking,name='book'),path('appointment/<uuid:uid>/decision/',h.decide,name='appointment_decision'),path('appointment/<uuid:uid>/join/',h.join_visit,name='appointment_join'),path('office/healthcare/',h.office_controls,name='care_office'),path('office/credential/<int:pk>/',h.licence_review,name='licence_review')]

from . import verification as k
from . import records as rec
urlpatterns += [path("provider/evidence/professional-licence/",rec.professional,name="records_professional")]
urlpatterns += [path("provider/verification/",k.overview,name="provider_verification"),path("provider/evidence/<str:kind>/",k.upload,name="provider_evidence"),path("office/evidence/<int:pk>/",k.download,name="office_evidence")]

from . import operations as o
urlpatterns += [path('operations/team/',o.team,name='operations_team'),path('operations/team/<int:pk>/status/',o.member_status,name='operations_member_status'),path('operations/invites/<int:pk>/cancel/',o.cancel_invite,name='operations_cancel_invite'),path('team/accept/',o.accept,name='operations_accept'),path('operations/mfa/',o.mfa,name='operations_mfa'),path('operations/workspace/',o.workspace,name='operations_workspace'),path('operations/communications/',o.communications,name='operations_communications'),path('operations/communications/<uuid:uid>/action/',o.meeting_action,name='operations_meeting_action')]
from . import conferencing as g
urlpatterns += [path('operations/conferences/',g.index,name='operations_conferences'),path('operations/conferences/<uuid:uid>/decision/',g.decision),path('operations/conferences/<uuid:uid>/room/',g.room),path('operations/conferences/<uuid:uid>/start/',g.start),path('operations/conferences/<uuid:uid>/events/',g.events),path('operations/conferences/<uuid:uid>/signal/',g.signal),path('operations/conferences/<uuid:uid>/stop/',g.stop),path('conference.js',g.js)]
urlpatterns += [path('office/provider-invite/',o.provider_invite,name='operations_provider_invite')]

urlpatterns += [path('clinical/patient/mfa/',rec.patient_mfa,name='records_patient_mfa'),path('clinical/encounter/<uuid:uid>/',rec.encounter,name='records_encounter'),path('clinical/order/<uuid:uid>/',rec.order_detail,name='records_order'),path('clinical/service/inbox/',rec.service_inbox,name='records_inbox'),path('office/professional-licences/',rec.review_office,name='records_review'),path('office/professional-licence/<int:pk>/download/',rec.licence_download),path('office/professional-licence/<int:pk>/review/',rec.licence_review)]

urlpatterns += [path('clinical/history/',rec.history,name='records_history')]

from . import facility as f
urlpatterns += [path('facility/clinicians/',f.roster,name='facility_roster'),path('facility/clinicians/<int:pk>/revoke/',f.revoke),path('doctor/affiliations/',f.doctor_affiliations,name='facility_affiliations'),path('doctor/affiliations/<int:pk>/decision/',f.doctor_decide),path('facility/appointments/',f.schedule,name='facility_schedule')]

from . import commercial as b
urlpatterns += [path('plans/',b.public_plans,name='health_plans'),path('provider/profile/',b.profile,name='health_provider_profile'),path('provider/billing/',b.billing,name='health_billing'),path('provider/billing/<uuid:uid>/action/',b.quote_action),path('office/health-commercial/',b.office,name='health_commercial_office'),path('office/health-plans/<int:pk>/',b.price),path('office/health-quotes/<uuid:uid>/',b.review_quote)]
from django.http import HttpResponse
from pathlib import Path
def registration_js(request):return HttpResponse((Path(__file__).resolve().parent.parent/'static/provider-registration.js').read_text(),content_type='application/javascript')
urlpatterns += [path('provider-registration.js',registration_js)]

from . import office_security as sec
urlpatterns += [path("office/security/",sec.security,name="office_security")]

from . import management_office as management
urlpatterns += [path('super-admin/',management.super_admin,name='super_admin'),path('management/',management.management,name='apt_management')]

from . import office_recovery as recovery
urlpatterns += [path('office/mfa/recover/', recovery.recover, name='office_recovery'),path('office-recovery.js', recovery.js, name='office_recovery_js')]

from . import facility_directory as directory
urlpatterns += [path('facility/directory/',directory.directory,name='facility_directory'),path('facility/directory/<int:pk>/',directory.branch_detail,name='facility_branch'),path('facility/directory/<int:pk>/state/',directory.state,name='facility_directory_state')]

from . import doctor_schedule as appointments
urlpatterns += [path('doctor/schedule/',appointments.schedule,name='doctor_schedule'),path('doctor/schedule/<int:pk>/close/',appointments.close,name='doctor_slot_close')]

from . import provider_directory as public_directory
urlpatterns += [path('providers/',public_directory.directory,name='public_provider_directory'),path('providers/id/<int:provider_id>/',public_directory.by_id,name='public_provider'),path('providers/<slug:slug>/',public_directory.profile,name='provider_portal'),path('provider/public-portal/',public_directory.manage,name='provider_public_portal'),path('patient/preferred-provider/',public_directory.preference,name='patient_preferred_provider')]
from . import navigation as nav
urlpatterns += [path('services/<slug:slug>/',nav.service,name='service_detail'),path('pathways/<slug:slug>/',nav.pathway,name='provider_pathway')]
from . import sponsorship as sponsorship
urlpatterns += [
    path('sponsored/',sponsorship.public_directory,name='health_public_sponsorships'),
    path('provider/sponsorship/',sponsorship.sponsor,name='health_sponsorship'),
    path('provider/sponsorship/<uuid:uid>/action/',sponsorship.provider_action,name='health_sponsorship_action'),
    path('office/sponsorship/',sponsorship.office,name='health_sponsorship_office'),
    path('office/sponsorship/<uuid:uid>/',sponsorship.review,name='health_sponsorship_review'),
]

from .inpatient_urls import urlpatterns as inpatient_patterns
urlpatterns += inpatient_patterns

from . import finance
urlpatterns += [
    path('finance-print.css',finance.print_css,name='medical_finance_print_css'),
    path('facility/finance/',finance.dashboard,name='medical_finance'),
    path('facility/finance/create/<str:kind>/<uuid:uid>/',finance.issue,name='medical_invoice_issue'),
    path('facility/finance/invoice/<uuid:uid>/',finance.detail,name='medical_invoice'),
    path('facility/finance/invoice/<uuid:uid>/receipt/',finance.receive,name='medical_invoice_receipt'),
    path('facility/finance/invoice/<uuid:uid>/void/',finance.void,name='medical_invoice_void'),
    path('patient/billing/consent/<str:kind>/<uuid:uid>/',finance.consent,name='medical_billing_consent'),
    path('patient/billing/',finance.patient_billing,name='medical_patient_billing'),
    path('patient/billing/<uuid:uid>/',finance.patient_detail,name='medical_patient_invoice'),
]

from . import provider_usage
urlpatterns += [path('office/providers-billing/',provider_usage.index,name='health_provider_usage'),path('office/providers-billing/<int:pk>/',provider_usage.detail,name='health_provider_usage_detail')]
from .workspace_preview_urls import urlpatterns as workspace_preview_patterns
urlpatterns += workspace_preview_patterns

from . import referral
urlpatterns += [path('provider/referral-lookup/',referral.lookup,name='health_referral_lookup'),path('health-referral.js',referral.js)]
