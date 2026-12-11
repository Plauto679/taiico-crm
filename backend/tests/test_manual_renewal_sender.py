from unittest.mock import patch

import pytest
from fastapi import HTTPException
from services.renovaciones import manual_renewal_smtp_settings


def test_personal_account_takes_precedence():
    settings = {'sender': 'operator@example.com', 'password': 'test-only'}
    with patch('services.renovaciones.smtp_settings_for', return_value=settings) as personal, \
         patch('services.renovaciones.smtp_settings_for_email_address') as default:
        assert manual_renewal_smtp_settings('operator@example.com') is settings
        personal.assert_called_once_with('operator@example.com')
        default.assert_not_called()


def test_missing_personal_account_uses_clientes_credentials():
    settings = {'sender': 'clientes@taiico.com', 'user': 'clientes@taiico.com',
                'password': 'test-only', 'host': 'smtp.gmail.com', 'port': 587,
                'use_starttls': True}
    with patch('services.renovaciones.smtp_settings_for', return_value=None), \
         patch('services.renovaciones.smtp_settings_for_email_address', return_value=settings) as default:
        assert manual_renewal_smtp_settings('operator@example.com') == {
            **settings, 'sender_source': 'default_configuration',
        }
        default.assert_called_once_with('clientes@taiico.com')
        assert 'sender_source' not in settings


def test_missing_both_accounts_explains_default_configuration_failure():
    with patch('services.renovaciones.smtp_settings_for', return_value=None), \
         patch('services.renovaciones.smtp_settings_for_email_address', return_value=None):
        with pytest.raises(HTTPException) as error:
            manual_renewal_smtp_settings('operator@example.com')
        assert error.value.status_code == 422
        assert 'clientes@taiico.com' in error.value.detail


def test_invalid_personal_credentials_do_not_silently_change_sender():
    with patch('services.renovaciones.smtp_settings_for', side_effect=RuntimeError('Unable to decrypt')), \
         patch('services.renovaciones.smtp_settings_for_email_address') as default:
        with pytest.raises(RuntimeError, match='Unable to decrypt'):
            manual_renewal_smtp_settings('operator@example.com')
        default.assert_not_called()
