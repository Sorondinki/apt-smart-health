"""Role-specific registration; title declarations are independently verified, not privileges."""
from django import forms
from .models import ROLES
DESIGNATIONS={
 'hospital':[('cmd','Chief Medical Director (CMD)'),('hospital_md','Managing Director (administrative representative)'),('hospital_medical_director','Medical Director (MD)'),('hospital_admin','Authorised hospital administrator')],
 'clinic':[('ic','Clinic In-Charge (IC)'),('clinic_md','Medical Director / clinician in charge'),('clinic_admin','Authorised clinic administrator')],
 'doctor':[('private_doctor','Independent doctor / practice owner')],
 'lab':[('lab_director','Laboratory director / scientist in charge'),('lab_admin','Authorised laboratory representative')],
 'pharmacy':[('superintendent','Superintendent / pharmacist in charge'),('pharmacy_admin','Authorised pharmacy representative')],
 'partner':[('partner_rep','Authorised organisation representative')],
}
KINDS={
 'hospital':[('teaching','Teaching hospital / tertiary facility'),('specialist','Specialist hospital'),('general','Large general hospital'),('private_hospital','Large private hospital'),('community_hospital','Mid-size community hospital'),('medical_centre','Mid-size hospital / medical centre')],
 'clinic':[('outpatient','Outpatient clinic'),('primary_care','Primary healthcare centre'),('specialty_clinic','Specialty clinic'),('community_clinic','Community clinic')],
 'doctor':[('solo','Independent practice'),('group_practice','Group practice')],
 'lab':[('diagnostic','Diagnostic laboratory'),('specialty_lab','Specialised laboratory')],
 'pharmacy':[('retail','Community / retail pharmacy'),('hospital_pharmacy','Hospital pharmacy'),('other_licensed_pharmacy','Other licensed pharmacy')],
 'partner':[('health_tech','Healthcare technology'),('other_partner','Other non-clinical partner')],
}
def labelled(mapping,role,value):
    return dict(mapping.get(role,[])).get(value,'Not supplied')
SMALL_HOSPITAL_KINDS={'community_hospital','medical_centre'}
def plan_segment(p):
    return 'medical_center' if p.role=='hospital' and p.institution_kind in SMALL_HOSPITAL_KINDS else p.role
def profile_complete(p):
    return bool(p.representative_name and p.location and p.designation in dict(DESIGNATIONS.get(p.role,[])) and p.institution_kind in dict(KINDS.get(p.role,[])))
def identity_kwargs(data):
    return {k:data[k] for k in ('representative_name','designation','institution_kind','location')}
def title(p):return labelled(DESIGNATIONS,p.role,p.designation)
def kind(p):return labelled(KINDS,p.role,p.institution_kind)
class IdentityFields(forms.Form):
    role=forms.ChoiceField(choices=ROLES,label='Provider pathway')
    label=forms.CharField(max_length=80,label='Registered practice or institution name')
    representative_name=forms.CharField(max_length=100,label='Full name of authorised account representative')
    designation=forms.ChoiceField(choices=list(DESIGNATIONS.items()),label='Representative designation')
    institution_kind=forms.ChoiceField(choices=list(KINDS.items()),label='Institution category')
    location=forms.CharField(max_length=120,label='State / LGA / town or service location')
    def clean(self):
        data=super().clean();role=data.get('role')
        if role in DESIGNATIONS and data.get('designation') not in dict(DESIGNATIONS[role]):self.add_error('designation','Choose a designation appropriate to your provider pathway.')
        if role in KINDS and data.get('institution_kind') not in dict(KINDS[role]):self.add_error('institution_kind','Choose a category appropriate to your provider pathway.')
        return data
class ProfileForm(IdentityFields):
    def __init__(self,p,*args,**kwargs):
        kwargs['initial']={'role':p.role,'label':p.label,'representative_name':p.representative_name,'designation':p.designation,'institution_kind':p.institution_kind,'location':p.location}
        super().__init__(*args,**kwargs);self.fields['role'].disabled=True;self.fields['label'].disabled=True
