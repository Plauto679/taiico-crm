import pytest

from services import renewal_documents as documents


def test_approved_guide_is_added_once_and_preserves_policy():
    policy = {"name": "Caratula.pdf", "content": b"policy"}
    result = documents.metlife_gmm_email_attachments([policy])
    assert result[0]["content"] == b"policy"
    guide = result[1]
    assert guide["content"] == documents.METLIFE_PAYMENT_GUIDE.read_bytes()
    assert guide["mime_type"] == "application/pdf"
    assert len(documents.metlife_gmm_email_attachments(result)) == 2
    renamed = {**guide, "name": "Guia_Taiico_Pago_MetLife_Final.pdf"}
    assert len(documents.metlife_gmm_email_attachments([policy, renamed])) == 2


def test_guide_does_not_mask_agent_only_documents():
    with pytest.raises(documents.UnsafeRenewalDocuments):
        documents.metlife_gmm_email_attachments([{"name": "Comisiones.pdf", "content": b"private"}])


def test_missing_or_invalid_guide_blocks_mail(monkeypatch, tmp_path):
    guide = tmp_path / "guide.pdf"
    monkeypatch.setattr(documents, "METLIFE_PAYMENT_GUIDE", guide)
    with pytest.raises(documents.UnsafeRenewalDocuments):
        documents.metlife_gmm_email_attachments([])
    guide.write_bytes(b"not a pdf")
    with pytest.raises(documents.UnsafeRenewalDocuments):
        documents.metlife_gmm_email_attachments([])


def test_guide_counts_towards_attachment_size_limit():
    with pytest.raises(documents.UnsafeRenewalDocuments):
        documents.metlife_gmm_email_attachments([
            {"name": "Caratula.pdf", "content": b"x" * (25 * 1024 * 1024)}
        ])
