from django.db import migrations, models
class Migration(migrations.Migration):
    dependencies=[('onboard','0018_medical_finance')]
    operations=[migrations.AddField(model_name='provider',name='trial_started',field=models.DateTimeField(null=True,blank=True,editable=False))]
