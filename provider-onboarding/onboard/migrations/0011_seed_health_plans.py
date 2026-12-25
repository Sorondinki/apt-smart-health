from django.db import migrations
PLANS={
'hospital':[('starter','Hospital Core',20,10,300),('professional','Hospital Advanced',75,35,1500),('enterprise','Hospital Enterprise',200,100,5000)],
'medical_center':[('starter','Medical Centre Essential',10,5,150),('professional','Medical Centre Growth',35,15,750),('enterprise','Medical Centre Premium',80,35,2500)],
'clinic':[('starter','Clinic Essential',5,3,100),('professional','Clinic Growth',15,10,400),('enterprise','Clinic Premium',40,25,1000)],
'doctor':[('starter','Doctor Starter',0,0,30),('professional','Doctor Professional',0,0,100),('enterprise','Doctor Practice Plus',0,0,300)],
'lab':[('starter','Lab Essential',3,0,150),('professional','Lab Professional',12,0,600),('enterprise','Lab Network',40,0,2000)],
'pharmacy':[('starter','Pharmacy Essential',3,0,150),('professional','Pharmacy Professional',12,0,600),('enterprise','Pharmacy Network',40,0,2000)],
'partner':[('starter','Partner Connect',0,0,0),('professional','Partner Professional',0,0,0),('enterprise','Partner Enterprise',0,0,0)],
}
def seed(apps,schema_editor):
    Plan=apps.get_model('onboard','HealthPlan')
    for segment,rows in PLANS.items():
        role='hospital' if segment=='medical_center' else segment
        for level,name,staff,clinicians,workload in rows:
            Plan.objects.get_or_create(segment=segment,level=level,defaults={'role':role,'name':name,'staff_limit':staff,'clinician_limit':clinicians,'workload_guideline':workload,'price_kobo':None,'published':False})
class Migration(migrations.Migration):
    dependencies=[('onboard','0010_application_designation_application_institution_kind_and_more')]
    operations=[migrations.RunPython(seed,migrations.RunPython.noop)]
