from io import StringIO
from unittest.mock import patch
import base64
from django.test import TestCase
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django_otp.plugins.otp_totp.models import TOTPDevice
from django_otp.oath import TOTP
class RotateTests(TestCase):
    def test_rotation_requires_password_and_new_code(self):
        p='Long-office-test-passphrase!817'; u=get_user_model().objects.create_user('office@example.invalid',password=p,is_staff=True)
        old=TOTPDevice.objects.create(user=u,name='old',confirmed=True); original=u.password
        with patch('onboard.management.commands.rotate_office_mfa.getpass',side_effect=['wrong']):
            with self.assertRaises(CommandError): call_command('rotate_office_mfa',u.username,stdout=StringIO())
        self.assertTrue(TOTPDevice.objects.filter(pk=old.pk).exists())
        with patch('onboard.management.commands.rotate_office_mfa.getpass',side_effect=[p,'invalid']):
            with self.assertRaises(CommandError): call_command('rotate_office_mfa',u.username,stdout=StringIO())
        self.assertEqual(TOTPDevice.objects.filter(user=u).count(),1); self.assertTrue(TOTPDevice.objects.filter(pk=old.pk).exists())
        out=StringIO()
        def verified(prompt):
            if 'password' in prompt: return p
            key=out.getvalue().strip().splitlines()[-1]; key=base64.b32decode(key+'='*((-len(key))%8))
            return f'{TOTP(key).token():06d}'
        with patch('onboard.management.commands.rotate_office_mfa.getpass',side_effect=verified): call_command('rotate_office_mfa',u.username,stdout=out)
        self.assertIn('OFFICE MFA ROTATED',out.getvalue()); self.assertFalse(TOTPDevice.objects.filter(pk=old.pk).exists()); self.assertEqual(TOTPDevice.objects.filter(user=u,confirmed=True).count(),1); u.refresh_from_db(); self.assertEqual(u.password,original)
