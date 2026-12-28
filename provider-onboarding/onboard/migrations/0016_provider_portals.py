from django.db import migrations,models
import django.db.models.deletion
class Migration(migrations.Migration):
    dependencies=[('onboard','0015_sponsorship')]
    operations=[
        migrations.AddField(model_name='provider',name='public_listing',field=models.BooleanField(default=False,db_default=False)),
        migrations.AddField(model_name='patientenrollment',name='preferred_provider',field=models.ForeignKey(null=True,blank=True,on_delete=django.db.models.deletion.SET_NULL,related_name='+',to='onboard.provider')),
        migrations.AddField(model_name='patientprofile',name='preferred_provider',field=models.ForeignKey(null=True,blank=True,on_delete=django.db.models.deletion.SET_NULL,related_name='+',to='onboard.provider')),
    ]
