import os
import datetime
import uuid
from pathlib import Path
from sqlalchemy import (
    create_engine, Column, String, Integer, Numeric, Boolean,
    DateTime, Date, ForeignKey, Text, JSON, LargeBinary, UniqueConstraint, Index, func
)
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker, relationship
from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent

# Load env file if it exists
load_dotenv(BACKEND_DIR / ".env")

# Database Connection URL (Postgres/AlloyDB in production, falls back to SQLite for local fallback)
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{BACKEND_DIR / 'taiico_local_fallback.db'}")

engine = create_engine(
    DATABASE_URL, 
    # Only use connect_args for sqlite to avoid thread safety errors during local dev
    connect_args={"check_same_thread": False, "timeout": 30} if DATABASE_URL.startswith("sqlite") else {}
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


class SuraEmissionLoad(Base):
    __tablename__ = 'sura_emission_loads'
    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    filename = Column(String(255), nullable=False)
    sha256 = Column(String(64), nullable=False, index=True)
    created_by = Column(String(320), nullable=False)
    created_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)
    applied_at = Column(DateTime, nullable=True, index=True)
    base_revision = Column(String(64), nullable=False)
    original = Column(LargeBinary, nullable=False)
    parsed = Column(JSON, nullable=False)


class SuraPortfolioHistory(Base):
    __tablename__ = 'sura_portfolio_history'
    policy_id = Column(String(64), primary_key=True)
    summary = Column(JSON, nullable=False)


class SuraDocumentRecord(Base):
    __tablename__ = 'sura_document_records'
    id = Column(String(64), primary_key=True)
    summary = Column(JSON, nullable=False)
    evidence = Column(JSON, nullable=False)


class SuraRenewalFolder(Base):
    __tablename__ = 'sura_renewal_folders'
    policy_id = Column(String(64), primary_key=True)
    start_date = Column(String(10), primary_key=True)
    end_date = Column(String(10), primary_key=True)
    client_id = Column(String(36), primary_key=True)
    url = Column(Text, nullable=False)


class SuraRenewalStatus(Base):
    __tablename__ = 'sura_renewal_statuses'
    policy_id = Column(String(64), primary_key=True)
    start_date = Column(String(10), primary_key=True)
    end_date = Column(String(10), primary_key=True)
    status = Column(String(100), nullable=False)
    updated_by = Column(String(320), nullable=False)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow, nullable=False)


class SuraPolicyClient(Base):
    __tablename__ = 'sura_policy_clients'
    policy_id = Column(String(64), primary_key=True)
    client_id = Column(String(36), ForeignKey('clients.id'), nullable=True, index=True)
    source_names = Column(JSON, nullable=False, default=list)
    agent_codes = Column(JSON, nullable=False, default=list)
    issue = Column(Text, nullable=True)
    client = relationship('Client', back_populates='sura_policies')

def get_db():
    """Dependency helper to get a database session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

# 1. User Model
class User(Base):
    __tablename__ = "users"
    
    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    name = Column(String(255), nullable=False)
    email = Column(String(255), unique=True, nullable=False)
    role = Column(String(50), nullable=False) # management, broker, prospectador, cobranza, claims, recruiter, etc.
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow)

    # Relationships
    clients = relationship("Client", back_populates="responsible_user")
    leads = relationship("Lead", back_populates="assigned_user")
    policies = relationship("Policy", back_populates="responsible_user")
    tasks = relationship("Task", back_populates="assigned_user")
    escalations = relationship("Escalation", back_populates="assigned_user")
    approvals_reviewed = relationship("HumanApproval", back_populates="reviewed_by_user")
    strategy_proposals = relationship("StrategyProposal", back_populates="approved_by_user")


class HomeWidgetPreference(Base):
    __tablename__ = "home_widget_preferences"

    username = Column(String(320), primary_key=True)
    module_keys = Column(JSON, nullable=False, default=list)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow, nullable=False)


class CorporateMeeting(Base):
    __tablename__ = "corporate_meetings"
    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    data = Column(JSON, nullable=False)
    version = Column(Integer, nullable=False)
    __mapper_args__ = {"version_id_col": version}


class CompanyAsset(Base):
    __tablename__ = "company_assets"
    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    code = Column(String(60), nullable=False, unique=True)
    name = Column(String(150), nullable=False)
    category = Column(String(50), nullable=False)
    serial = Column(String(100), unique=True)
    history = Column(JSON, nullable=False, default=list)
    version = Column(Integer, nullable=False)
    __mapper_args__ = {"version_id_col": version}


class PortalAccount(Base):
    __tablename__ = "portal_accounts"

    id = Column(String(64), primary_key=True)
    name = Column(String(100), nullable=False)
    encrypted = Column(LargeBinary, nullable=False)
    updated_at = Column(DateTime, nullable=False)
    version = Column(Integer, nullable=False)
    __mapper_args__ = {"version_id_col": version}


class UserMailConfiguration(Base):
    __tablename__ = "user_mail_configurations"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    username = Column(String(255), unique=True, nullable=False, index=True)
    email_address = Column(String(255), nullable=False)
    smtp_host = Column(String(255), default="smtp.gmail.com", nullable=False)
    smtp_port = Column(Integer, default=587, nullable=False)
    use_starttls = Column(Boolean, default=True, nullable=False)
    encrypted_password = Column(Text, nullable=False)
    last_verified_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow, nullable=False)


class PasswordResetToken(Base):
    __tablename__ = "password_reset_tokens"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    username = Column(String(255), nullable=False, index=True)
    token_hash = Column(String(64), unique=True, nullable=False, index=True)
    expires_at = Column(DateTime, nullable=False)
    used_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    occurred_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False, index=True)
    username = Column(String(255), nullable=False, index=True)
    module = Column(String(100), nullable=False, index=True)
    action = Column(String(100), nullable=False, index=True)
    entity_type = Column(String(100), nullable=True)
    entity_id = Column(String(255), nullable=True, index=True)
    http_method = Column(String(10), nullable=False)
    endpoint = Column(String(500), nullable=False)
    status_code = Column(Integer, nullable=False)
    outcome = Column(String(20), nullable=False, index=True)
    changes_json = Column("changes", JSON, default={})
    ip_address = Column(String(100), nullable=True)
    user_agent = Column(String(500), nullable=True)
    drive_snapshot = Column(String(500), nullable=True)


class Campaign(Base):
    __tablename__ = "campaigns"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    name = Column(String(255), nullable=False)
    subject = Column(String(500), nullable=False)
    body = Column(Text, nullable=False)
    status = Column(String(30), default="borrador", nullable=False, index=True)
    segment_json = Column("segment", JSON, default={}, nullable=False)
    created_by = Column(String(255), nullable=False, index=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow, nullable=False)


class CampaignDelivery(Base):
    __tablename__ = "campaign_deliveries"
    __table_args__ = (UniqueConstraint("campaign_id", "recipient_key", name="uq_campaign_delivery_recipient"),)

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    campaign_id = Column(String(36), ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False, index=True)
    recipient_key = Column(String(500), nullable=False)
    policy_number = Column(String(100), nullable=True, index=True)
    rfc = Column(String(20), nullable=True, index=True)
    client_name = Column(String(500), nullable=False)
    email = Column(String(320), nullable=True, index=True)
    rendered_subject = Column(String(500), nullable=True)
    rendered_body = Column(Text, nullable=True)
    status = Column(String(40), nullable=False, index=True)
    error_detail = Column(Text, nullable=True)
    attempts = Column(Integer, default=0, nullable=False)
    sent_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow, nullable=False)

# 2. Insurer Model
class Insurer(Base):
    __tablename__ = "insurers"
    
    id = Column(String(50), primary_key=True) # metlife, sura, aarco, axa
    name = Column(String(255), nullable=False)
    portal_url = Column(String(500), nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    products = relationship("Product", back_populates="insurer")
    policies = relationship("Policy", back_populates="insurer")

# 3. Product Model
class Product(Base):
    __tablename__ = "products"
    
    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    insurer_id = Column(String(50), ForeignKey("insurers.id"), nullable=False)
    name = Column(String(255), nullable=False)
    branch = Column(String(50), nullable=False) # VIDA, GMM, AUTOS, DANOS
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    insurer = relationship("Insurer", back_populates="products")
    policies = relationship("Policy", back_populates="product")
    leads = relationship("Lead", back_populates="product")

# 4. Client Model
class Client(Base):
    __tablename__ = "clients"
    
    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    full_name = Column(String(255), nullable=False)
    rfc = Column(String(50), nullable=True, index=True)
    __table_args__ = (Index("ix_clients_rfc_lookup", func.upper(func.trim(rfc))),)
    email = Column(String(255), unique=False, nullable=True) # Changed from unique=True to allow corporate and family shared emails
    phone = Column(String(50), nullable=True)
    identity_status = Column(String(30), default="prospect", nullable=False, index=True)
    drive_folder_id = Column(String(255), nullable=True, index=True)
    drive_folder_url = Column(String(1000), nullable=True)
    drive_folder_name = Column(String(500), nullable=True)
    drive_verified_at = Column(DateTime, nullable=True)
    responsible_user_id = Column(String(36), ForeignKey("users.id"), nullable=False)
    status = Column(String(50), default="active", nullable=False) # active, inactive
    communication_preference = Column(String(50), default="email")
    risk_profile = Column(String(50), default="low")
    metadata_json = Column("metadata", JSON, default={}) # Store wallet, relationships, notes
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow)

    responsible_user = relationship("User", back_populates="clients")
    policies = relationship("Policy", back_populates="client")
    sura_policies = relationship('SuraPolicyClient', back_populates='client')
    payments = relationship("Payment", back_populates="client")
    renewals = relationship("Renewal", back_populates="client")
    claims = relationship("Claim", back_populates="client")
    documents = relationship("Document", back_populates="client")
    conversations = relationship("Conversation", back_populates="client")
    promotorias = relationship(
        "ClientPromotoria",
        back_populates="client",
        cascade="all, delete-orphan",
    )


class ClientPromotoria(Base):
    __tablename__ = "client_promotorias"
    __table_args__ = (
        UniqueConstraint("client_id", "promotoria", name="uq_client_promotoria"),
    )

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    client_id = Column(String(36), ForeignKey("clients.id", ondelete="CASCADE"), nullable=False, index=True)
    promotoria = Column(String(100), nullable=False, index=True)
    sources_json = Column("sources", JSON, default=list, nullable=False)
    created_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow, nullable=False)

    client = relationship("Client", back_populates="promotorias")

# 5. Lead Model
class Lead(Base):
    __tablename__ = "leads"
    
    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    name = Column(String(255), nullable=False)
    phone = Column(String(50), nullable=True)
    email = Column(String(255), nullable=True)
    interest_type = Column(String(50), default="unknown", nullable=False) # policy, agent_recruitment, unknown
    product_id = Column(String(36), ForeignKey("products.id"), nullable=True)
    source_channel = Column(String(100), nullable=True)
    urgency = Column(String(50), default="medium")
    pipeline_stage = Column(String(50), default="new", nullable=False) # new, contacted, qualified, etc.
    qualification_score = Column(Numeric(3, 2), default=0.00)
    assigned_user_id = Column(String(36), ForeignKey("users.id"), nullable=True)
    metadata_json = Column("metadata", JSON, default={})
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow)

    product = relationship("Product", back_populates="leads")
    assigned_user = relationship("User", back_populates="leads")
    candidate = relationship("Candidate", back_populates="lead", uselist=False)
    conversations = relationship("Conversation", back_populates="lead")

# 6. Policy Model
class Policy(Base):
    __tablename__ = "policies"
    
    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    policy_number = Column(String(100), unique=True, nullable=False)
    client_id = Column(String(36), ForeignKey("clients.id"), nullable=False)
    insurer_id = Column(String(50), ForeignKey("insurers.id"), nullable=False)
    product_id = Column(String(36), ForeignKey("products.id"), nullable=False)
    effective_start_date = Column(Date, nullable=False)
    effective_end_date = Column(Date, nullable=False)
    status = Column(String(50), default="in_force", nullable=False) # in_force, lapsed, cancelled, renewed
    premium_amount = Column(Numeric(12, 2), nullable=False)
    payment_frequency = Column(String(50), nullable=False) # monthly, quarterly, semi_annual, annual
    responsible_user_id = Column(String(36), ForeignKey("users.id"), nullable=False)
    document_link = Column(String(500), nullable=True)
    commission_percentage = Column(Numeric(5, 2), default=0.00, nullable=False)
    metadata_json = Column("metadata", JSON, default={})
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow)

    client = relationship("Client", back_populates="policies")
    insurer = relationship("Insurer", back_populates="policies")
    product = relationship("Product", back_populates="policies")
    responsible_user = relationship("User", back_populates="policies")
    payments = relationship("Payment", back_populates="policy")
    renewals = relationship("Renewal", foreign_keys="[Renewal.original_policy_id]", back_populates="original_policy")
    claims = relationship("Claim", back_populates="policy")
    documents = relationship("Document", back_populates="policy")

# 7. Payment Model
class Payment(Base):
    __tablename__ = "payments"
    
    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    policy_id = Column(String(36), ForeignKey("policies.id"), nullable=False)
    client_id = Column(String(36), ForeignKey("clients.id"), nullable=False)
    expected_amount = Column(Numeric(12, 2), nullable=False)
    paid_amount = Column(Numeric(12, 2), default=0.00)
    due_date = Column(Date, nullable=False)
    received_date = Column(Date, nullable=True)
    status = Column(String(50), default="expected", nullable=False) # expected, paid, missing, late, partial, unconfirmed, etc.
    source_file = Column(String(255), nullable=True)
    grace_period_deadline = Column(Date, nullable=False)
    cancellation_risk_level = Column(String(50), default="none")
    evidence_document_id = Column(String(36), ForeignKey("documents.id"), nullable=True)
    reconciliation_confidence = Column(Numeric(3, 2), default=1.00)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow)

    policy = relationship("Policy", back_populates="payments")
    client = relationship("Client", back_populates="payments")
    evidence_document = relationship("Document", foreign_keys=[evidence_document_id])

# 8. Renewal Model
class Renewal(Base):
    __tablename__ = "renewals"
    __table_args__ = (Index("ix_renewals_policy_deadline", "original_policy_id", "renewal_deadline"),)
    
    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    original_policy_id = Column(String(36), ForeignKey("policies.id"), nullable=False)
    client_id = Column(String(36), ForeignKey("clients.id"), nullable=False)
    status = Column(String(50), default="not_started", nullable=False) # not_started, approaching, in_progress, renewed, etc.
    renewal_deadline = Column(Date, nullable=False)
    paid_until = Column(Date, nullable=True)
    renewal_quote_amount = Column(Numeric(12, 2), nullable=True)
    renewal_policy_id = Column(String(36), ForeignKey("policies.id"), nullable=True)
    requested_modifications = Column(JSON, default={})
    insurer_response = Column(Text, nullable=True)
    client_decision = Column(String(50), nullable=True) # accept, negotiate, reject
    risk_level = Column(String(50), default="none")
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow)

    original_policy = relationship("Policy", foreign_keys=[original_policy_id], back_populates="renewals")
    client = relationship("Client", back_populates="renewals")
    renewal_policy = relationship("Policy", foreign_keys=[renewal_policy_id])

# 8b. Policy Document Retrieval Queue Model
class PolicyDocumentRetrievalTask(Base):
    __tablename__ = "policy_document_retrieval_tasks"
    __table_args__ = (
        UniqueConstraint(
            "insurer_id",
            "product_branch",
            "policy_number",
            "renewal_deadline",
            name="uq_policy_document_retrieval_identity",
        ),
    )

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    insurer_id = Column(String(50), nullable=False)
    product_branch = Column(String(50), nullable=False)
    policy_number = Column(String(100), nullable=False)
    original_policy_number = Column(String(100), nullable=True)
    client_name = Column(String(255), nullable=True)
    rfc = Column(String(50), nullable=True)
    renewal_deadline = Column(Date, nullable=False)
    days_until_renewal = Column(Integer, nullable=True)
    risk_level = Column(String(50), default="none", nullable=False)
    priority = Column(String(50), default="medium", nullable=False)
    status = Column(String(50), default="queued", nullable=False)
    document_status = Column(String(50), default="missing", nullable=False)
    expediente_link = Column(String(1000), nullable=True)
    target_drive_folder_id = Column(String(255), nullable=True)
    target_drive_folder_path = Column(String(1000), nullable=True)
    source_name = Column(String(100), nullable=False)
    source_path = Column(String(1000), nullable=True)
    source_sheet_name = Column(String(100), nullable=True)
    source_row_number = Column(Integer, nullable=True)
    source_row_hash = Column(String(64), nullable=False)
    source_payload = Column(JSON, nullable=False)
    normalized_payload = Column(JSON, default={})
    retrieval_adapter = Column(String(100), nullable=True)
    attempt_count = Column(Integer, default=0, nullable=False)
    last_attempt_at = Column(DateTime, nullable=True)
    last_error = Column(Text, nullable=True)
    queued_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)
    completed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow)


# 8c. Policy Document Retrieval Run Model
class PolicyDocumentRetrievalRun(Base):
    __tablename__ = "policy_document_retrieval_runs"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    adapter_name = Column(String(100), nullable=False)
    insurer_id = Column(String(50), nullable=True)
    product_branch = Column(String(50), nullable=True)
    status = Column(String(50), default="started", nullable=False)
    started_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)
    completed_at = Column(DateTime, nullable=True)
    queued_at_start = Column(Integer, default=0, nullable=False)
    selected_count = Column(Integer, default=0, nullable=False)
    processed_count = Column(Integer, default=0, nullable=False)
    succeeded_count = Column(Integer, default=0, nullable=False)
    failed_count = Column(Integer, default=0, nullable=False)
    escalated_count = Column(Integer, default=0, nullable=False)
    summary_email_to = Column(String(255), nullable=True)
    metadata_json = Column("metadata", JSON, default={})
    created_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)

    steps = relationship("PolicyDocumentRetrievalStep", back_populates="run")


# 8d. Policy Document Retrieval Step Model
class PolicyDocumentRetrievalStep(Base):
    __tablename__ = "policy_document_retrieval_steps"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    run_id = Column(String(36), ForeignKey("policy_document_retrieval_runs.id"), nullable=False)
    task_id = Column(String(36), ForeignKey("policy_document_retrieval_tasks.id"), nullable=False)
    step_name = Column(String(100), nullable=False)
    status = Column(String(50), nullable=False)
    started_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)
    completed_at = Column(DateTime, nullable=True)
    error_message = Column(Text, nullable=True)
    metadata_json = Column("metadata", JSON, default={})

    run = relationship("PolicyDocumentRetrievalRun", back_populates="steps")
    task = relationship("PolicyDocumentRetrievalTask")

# 9. Claim Model
class Claim(Base):
    __tablename__ = "claims"
    
    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    policy_id = Column(String(36), ForeignKey("policies.id"), nullable=False)
    client_id = Column(String(36), ForeignKey("clients.id"), nullable=False)
    claim_number = Column(String(100), nullable=True)
    status = Column(String(50), default="opened", nullable=False) # opened, documents_requested, etc.
    reported_date = Column(Date, nullable=False)
    resolution_date = Column(Date, nullable=True)
    escalation_level = Column(String(50), default="none")
    metadata_json = Column("metadata", JSON, default={})
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow)

    policy = relationship("Policy", back_populates="claims")
    client = relationship("Client", back_populates="claims")
    documents = relationship("Document", back_populates="claim")

# 10. Document Model
class Document(Base):
    __tablename__ = "documents"
    
    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    google_drive_id = Column(String(255), unique=True, nullable=False)
    name = Column(String(255), nullable=False)
    file_type = Column(String(50), nullable=False) # pdf, xlsx, docx
    category = Column(String(100), nullable=False) # policy_pdf, payment_evidence, crm_export, etc.
    client_id = Column(String(36), ForeignKey("clients.id"), nullable=True)
    policy_id = Column(String(36), ForeignKey("policies.id"), nullable=True)
    claim_id = Column(String(36), ForeignKey("claims.id"), nullable=True)
    status = Column(String(50), default="uploaded", nullable=False) # uploaded, verified, rejected
    uploaded_by = Column(String(100), nullable=False) # Agent ID or User ID
    drive_link = Column(String(500), nullable=False)
    metadata_json = Column("metadata", JSON, default={})
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow)

    client = relationship("Client", back_populates="documents")
    policy = relationship("Policy", back_populates="documents")
    claim = relationship("Claim", back_populates="documents")

# 11. Task Model
class Task(Base):
    __tablename__ = "tasks"
    
    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    title = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)
    status = Column(String(50), default="pending", nullable=False) # pending, completed, etc.
    priority = Column(String(50), default="medium", nullable=False) # low, medium, high, urgent
    assigned_agent = Column(String(100), nullable=True)
    assigned_user_id = Column(String(36), ForeignKey("users.id"), nullable=True)
    related_entity_type = Column(String(50), nullable=True) # policy, client, payment, claim, renewal, lead
    related_entity_id = Column(String(36), nullable=True)
    metadata_json = Column("metadata", JSON, default={})
    due_date = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow)

    assigned_user = relationship("User", back_populates="tasks")


class ClientContact(Base):
    __tablename__ = "client_contacts"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    client_id = Column(String(36), ForeignKey("clients.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(255), nullable=False)
    position = Column(String(255), nullable=True)
    area = Column(String(255), nullable=True)
    phone = Column(String(50), nullable=True)
    whatsapp = Column(String(50), nullable=True)
    email = Column(String(320), nullable=True)
    decision_role = Column(String(50), default="contact", nullable=False)
    is_primary = Column(Boolean, default=False, nullable=False)
    is_economic_decision_maker = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow, nullable=False)


class CommercialStage(Base):
    __tablename__ = "commercial_stages"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    code = Column(String(80), unique=True, nullable=False, index=True)
    name = Column(String(120), nullable=False)
    position = Column(Integer, nullable=False)
    base_conversion_rate = Column(Numeric(5, 2), default=0, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    metadata_json = Column("metadata", JSON, default={})
    created_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow, nullable=False)


class CommercialOpportunity(Base):
    __tablename__ = "commercial_opportunities"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    client_id = Column(String(36), ForeignKey("clients.id"), nullable=True, index=True)
    client_name = Column(String(255), nullable=False)
    product_id = Column(String(36), ForeignKey("products.id"), nullable=True, index=True)
    product_name = Column(String(255), nullable=False)
    business_line = Column(String(80), nullable=True)
    owner_agent_rfc = Column(String(50), nullable=False, index=True)
    owner_agent_name = Column(String(255), nullable=False)
    owner_promotoria = Column(String(100), nullable=False, index=True)
    potential_premium = Column(Numeric(14, 2), default=0, nullable=False)
    currency = Column(String(10), default="MXN", nullable=False)
    stage_id = Column(String(36), ForeignKey("commercial_stages.id"), nullable=False, index=True)
    status = Column(String(30), default="active", nullable=False, index=True)
    priority = Column(String(20), default="medium", nullable=False, index=True)
    source = Column(String(100), nullable=True)
    referred_by = Column(String(255), nullable=True)
    estimated_close_date = Column(Date, nullable=True)
    detected_need = Column(Text, nullable=True)
    description = Column(Text, nullable=True)
    competition = Column(String(255), nullable=True)
    decision_maker_access = Column(Boolean, nullable=True)
    financial_statements_available = Column(Boolean, nullable=True)
    economic_capacity = Column(String(50), nullable=True)
    relationship_level = Column(String(50), nullable=True)
    closed_premium = Column(Numeric(14, 2), nullable=True)
    issued_premium = Column(Numeric(14, 2), nullable=True)
    paid_premium = Column(Numeric(14, 2), nullable=True)
    policy_id = Column(String(36), ForeignKey("policies.id"), nullable=True, index=True)
    lost_reason = Column(String(100), nullable=True)
    close_comment = Column(Text, nullable=True)
    next_activity_at = Column(DateTime, nullable=True, index=True)
    created_by = Column(String(320), nullable=False)
    created_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow, nullable=False)

    client = relationship("Client")
    product = relationship("Product")
    stage = relationship("CommercialStage")
    policy = relationship("Policy")


class CommercialOpportunityQuote(Base):
    __tablename__ = "commercial_opportunity_quotes"
    __table_args__ = (
        UniqueConstraint("quote_id", name="uq_commercial_opportunity_quote_id"),
    )

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    opportunity_id = Column(String(36), ForeignKey("commercial_opportunities.id", ondelete="CASCADE"), nullable=False, index=True)
    quote_id = Column(String(100), nullable=False, index=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)


class CommercialOpportunityStageHistory(Base):
    __tablename__ = "commercial_opportunity_stage_history"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    opportunity_id = Column(String(36), ForeignKey("commercial_opportunities.id", ondelete="CASCADE"), nullable=False, index=True)
    stage_id = Column(String(36), ForeignKey("commercial_stages.id"), nullable=False, index=True)
    entered_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)
    exited_at = Column(DateTime, nullable=True)
    changed_by = Column(String(320), nullable=False)
    reason = Column(Text, nullable=True)
    metadata_json = Column("metadata", JSON, default={})


class CommercialStageTaskRule(Base):
    __tablename__ = "commercial_stage_task_rules"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    stage_id = Column(String(36), ForeignKey("commercial_stages.id", ondelete="CASCADE"), nullable=False, index=True)
    title = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)
    responsible_role = Column(String(100), nullable=True)
    assigned_user_id = Column(String(36), ForeignKey("users.id"), nullable=True, index=True)
    sla_business_days = Column(Integer, default=2, nullable=False)
    is_required = Column(Boolean, default=True, nullable=False)
    blocks_stage_change = Column(Boolean, default=True, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow, nullable=False)


class CommercialOpportunityTask(Base):
    __tablename__ = "commercial_opportunity_tasks"
    __table_args__ = (
        UniqueConstraint("stage_history_id", "rule_id", name="uq_commercial_stage_task_once"),
    )

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    opportunity_id = Column(String(36), ForeignKey("commercial_opportunities.id", ondelete="CASCADE"), nullable=False, index=True)
    stage_history_id = Column(String(36), ForeignKey("commercial_opportunity_stage_history.id", ondelete="CASCADE"), nullable=False, index=True)
    rule_id = Column(String(36), ForeignKey("commercial_stage_task_rules.id"), nullable=False, index=True)
    task_id = Column(String(36), ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False, unique=True, index=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)


class CommercialActivity(Base):
    __tablename__ = "commercial_activities"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    opportunity_id = Column(String(36), ForeignKey("commercial_opportunities.id", ondelete="CASCADE"), nullable=False, index=True)
    activity_type = Column(String(80), nullable=False)
    description = Column(Text, nullable=True)
    scheduled_at = Column(DateTime, nullable=False, index=True)
    responsible_user_id = Column(String(36), ForeignKey("users.id"), nullable=True, index=True)
    contact_id = Column(String(36), ForeignKey("client_contacts.id"), nullable=True, index=True)
    reminder_at = Column(DateTime, nullable=True)
    status = Column(String(30), default="pending", nullable=False, index=True)
    completed_at = Column(DateTime, nullable=True)
    created_by = Column(String(320), nullable=False)
    created_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow, nullable=False)

# 12. Conversation Model
class Conversation(Base):
    __tablename__ = "conversations"
    
    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    client_id = Column(String(36), ForeignKey("clients.id"), nullable=True)
    lead_id = Column(String(36), ForeignKey("leads.id"), nullable=True)
    channel = Column(String(50), nullable=False) # whatsapp, email, chat, google_chat
    status = Column(String(50), default="active", nullable=False)
    summary = Column(Text, nullable=True)
    sentiment = Column(String(50), default="neutral")
    transcript = Column(JSON, default=[]) # List of message objects
    last_message_at = Column(DateTime, nullable=False, default=datetime.datetime.utcnow)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow)

    client = relationship("Client", back_populates="conversations")
    lead = relationship("Lead", back_populates="conversations")

# 13. AgentAction Model
class AgentAction(Base):
    __tablename__ = "agent_actions"
    
    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    agent_name = Column(String(100), nullable=False)
    action_type = Column(String(100), nullable=False)
    status = Column(String(50), nullable=False) # started, completed, failed
    description = Column(Text, nullable=True)
    input_payload = Column(JSON, default={})
    output_payload = Column(JSON, default={})
    duration_ms = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

# 14. Escalation Model
class Escalation(Base):
    __tablename__ = "escalations"
    
    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    task_id = Column(String(36), ForeignKey("tasks.id"), nullable=True)
    agent_name = Column(String(100), nullable=False)
    title = Column(String(255), nullable=False)
    reason = Column(Text, nullable=False)
    priority = Column(String(50), default="high", nullable=False)
    status = Column(String(50), default="raised", nullable=False) # raised, resolved, etc.
    assigned_user_id = Column(String(36), ForeignKey("users.id"), nullable=False)
    related_entity_type = Column(String(50), nullable=False)
    related_entity_id = Column(String(36), nullable=False)
    resolved_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow)

    assigned_user = relationship("User", back_populates="escalations")
    task = relationship("Task")

# 15. HumanApproval Model
class HumanApproval(Base):
    __tablename__ = "human_approvals"
    
    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    requested_by = Column(String(100), nullable=False)
    action_name = Column(String(100), nullable=False)
    description = Column(Text, nullable=False)
    payload = Column(JSON, nullable=False)
    status = Column(String(50), default="pending", nullable=False) # pending, approved, rejected
    reviewed_by = Column(String(36), ForeignKey("users.id"), nullable=True)
    review_notes = Column(Text, nullable=True)
    reviewed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    reviewed_by_user = relationship("User", back_populates="approvals_reviewed")

# 16. Candidate Model
class Candidate(Base):
    __tablename__ = "candidates"
    
    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    lead_id = Column(String(36), ForeignKey("leads.id"), unique=True, nullable=False)
    onboarding_status = Column(String(50), default="not_started", nullable=False) # not_started, completed, etc.
    training_progress_pct = Column(Numeric(5, 2), default=0.00)
    has_credentials = Column(Boolean, default=False, nullable=False)
    metadata_json = Column("metadata", JSON, default={})
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow)

    lead = relationship("Lead", back_populates="candidate")

# 17. StrategyProposal Model
class StrategyProposal(Base):
    __tablename__ = "strategy_proposals"
    
    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    title = Column(String(255), nullable=False)
    content = Column(Text, nullable=False)
    status = Column(String(50), default="draft", nullable=False) # draft, approved, archived
    created_by = Column(String(100), default="plauto_mind", nullable=False)
    approved_by = Column(String(36), ForeignKey("users.id"), nullable=True)
    metadata_json = Column("metadata", JSON, default={})
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    approved_by_user = relationship("User", back_populates="strategy_proposals")


# 18. Source Document Model
class SourceDocument(Base):
    __tablename__ = "source_documents"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    storage_provider = Column(String(50), default="local_file", nullable=False)
    google_drive_file_id = Column(String(255), unique=True, nullable=True)
    google_drive_parent_id = Column(String(255), nullable=True)
    shared_drive_id = Column(String(255), nullable=True)
    source_uri = Column(String(1000), unique=True, nullable=False)
    web_view_link = Column(String(1000), nullable=True)
    original_filename = Column(String(255), nullable=False)
    mime_type = Column(String(100), nullable=True)
    source_category = Column(String(100), nullable=False)
    insurer_id = Column(String(50), nullable=True)
    product_branch = Column(String(50), nullable=True)
    source_period_start = Column(Date, nullable=True)
    source_period_end = Column(Date, nullable=True)
    drive_created_at = Column(DateTime, nullable=True)
    drive_modified_at = Column(DateTime, nullable=True)
    detected_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)
    archived_at = Column(DateTime, nullable=True)
    metadata_json = Column("metadata", JSON, default={})

    ingestion_runs = relationship("IngestionRun", back_populates="source_document")
    ingestion_records = relationship("IngestionRecord", back_populates="source_document")


# 19. Ingestion Run Model
class IngestionRun(Base):
    __tablename__ = "ingestion_runs"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    source_document_id = Column(String(36), ForeignKey("source_documents.id"), nullable=False)
    parser_name = Column(String(100), nullable=False)
    parser_version = Column(String(50), nullable=False)
    status = Column(String(50), default="started", nullable=False)
    started_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)
    completed_at = Column(DateTime, nullable=True)
    rows_read = Column(Integer, default=0, nullable=False)
    rows_imported = Column(Integer, default=0, nullable=False)
    rows_updated = Column(Integer, default=0, nullable=False)
    rows_skipped = Column(Integer, default=0, nullable=False)
    rows_failed = Column(Integer, default=0, nullable=False)
    error_summary = Column(Text, nullable=True)
    metadata_json = Column("metadata", JSON, default={})

    source_document = relationship("SourceDocument", back_populates="ingestion_runs")
    records = relationship("IngestionRecord", back_populates="ingestion_run")
    data_quality_issues = relationship("DataQualityIssue", back_populates="ingestion_run")


# 20. Ingestion Record Model
class IngestionRecord(Base):
    __tablename__ = "ingestion_records"
    __table_args__ = (
        UniqueConstraint("source_document_id", "sheet_name", "row_number", "row_hash", name="uq_ingestion_record_row_identity"),
    )

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    ingestion_run_id = Column(String(36), ForeignKey("ingestion_runs.id"), nullable=False)
    source_document_id = Column(String(36), ForeignKey("source_documents.id"), nullable=False)
    sheet_name = Column(String(100), nullable=True)
    row_number = Column(Integer, nullable=True)
    row_hash = Column(String(64), nullable=False)
    source_payload = Column(JSON, nullable=False)
    normalized_payload = Column(JSON, default={})
    related_object_type = Column(String(50), nullable=True)
    related_object_id = Column(String(36), nullable=True)
    reconciliation_status = Column(String(50), nullable=False)
    reconciliation_confidence = Column(Numeric(5, 2), nullable=True)
    issue_summary = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)

    ingestion_run = relationship("IngestionRun", back_populates="records")
    source_document = relationship("SourceDocument", back_populates="ingestion_records")
    payment_evidence_records = relationship("PaymentEvidenceRecord", back_populates="ingestion_record")
    reconciliation_matches = relationship("ReconciliationMatch", back_populates="ingestion_record")
    data_quality_issues = relationship("DataQualityIssue", back_populates="ingestion_record")


# 21. Payment Evidence Record Model
class PaymentEvidenceRecord(Base):
    __tablename__ = "payment_evidence_records"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    ingestion_record_id = Column(String(36), ForeignKey("ingestion_records.id"), nullable=False)
    payment_id = Column(String(36), ForeignKey("payments.id"), nullable=True)
    policy_id = Column(String(36), ForeignKey("policies.id"), nullable=True)
    client_id = Column(String(36), ForeignKey("clients.id"), nullable=True)
    insurer_id = Column(String(50), nullable=True)
    product_branch = Column(String(50), nullable=True)
    policy_number = Column(String(100), nullable=True)
    client_name = Column(String(255), nullable=True)
    evidence_type = Column(String(50), nullable=False)
    evidence_date = Column(Date, nullable=True)
    expected_amount = Column(Numeric(14, 2), nullable=True)
    paid_amount = Column(Numeric(14, 2), nullable=True)
    gross_commission_amount = Column(Numeric(14, 2), nullable=True)
    net_commission_amount = Column(Numeric(14, 2), nullable=True)
    tax_amount = Column(Numeric(14, 2), nullable=True)
    receipt_number = Column(String(100), nullable=True)
    insurer_reference = Column(String(255), nullable=True)
    receipt_status = Column(String(100), nullable=True)
    policy_status_source = Column(String(100), nullable=True)
    collection_channel = Column(String(255), nullable=True)
    commission_type = Column(String(255), nullable=True)
    payment_application_status = Column(String(100), nullable=True)
    reconciliation_status = Column(String(50), nullable=False)
    reconciliation_confidence = Column(Numeric(5, 2), nullable=True)
    metadata_json = Column("metadata", JSON, default={})
    created_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)

    ingestion_record = relationship("IngestionRecord", back_populates="payment_evidence_records")
    payment = relationship("Payment", foreign_keys=[payment_id])
    policy = relationship("Policy", foreign_keys=[policy_id])
    client = relationship("Client", foreign_keys=[client_id])


# 22. Reconciliation Match Model
class ReconciliationMatch(Base):
    __tablename__ = "reconciliation_matches"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    ingestion_record_id = Column(String(36), ForeignKey("ingestion_records.id"), nullable=False)
    matched_object_type = Column(String(50), nullable=False)
    matched_object_id = Column(String(36), nullable=True)
    match_basis = Column(String(100), nullable=False)
    confidence = Column(Numeric(5, 2), nullable=False)
    status = Column(String(50), nullable=False)
    created_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)

    ingestion_record = relationship("IngestionRecord", back_populates="reconciliation_matches")


# 23. Data Quality Issue Model
class DataQualityIssue(Base):
    __tablename__ = "data_quality_issues"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    ingestion_run_id = Column(String(36), ForeignKey("ingestion_runs.id"), nullable=True)
    ingestion_record_id = Column(String(36), ForeignKey("ingestion_records.id"), nullable=True)
    related_object_type = Column(String(50), nullable=True)
    related_object_id = Column(String(36), nullable=True)
    severity = Column(String(50), nullable=False)
    issue_type = Column(String(100), nullable=False)
    issue_summary = Column(Text, nullable=False)
    status = Column(String(50), default="open", nullable=False)
    assigned_user_id = Column(String(36), ForeignKey("users.id"), nullable=True)
    resolved_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)

    ingestion_run = relationship("IngestionRun", back_populates="data_quality_issues")
    ingestion_record = relationship("IngestionRecord", back_populates="data_quality_issues")
    assigned_user = relationship("User", foreign_keys=[assigned_user_id])


# Finance module. External CSV histories remain canonical; these tables provide
# a fast query index and durable, audited enrichment/decision state.
class FinanceSourceState(Base):
    __tablename__ = "finance_source_states"

    key = Column(String(50), primary_key=True)
    company = Column(String(20), nullable=False, index=True)
    bank = Column(String(50), nullable=False)
    source_path = Column(Text, nullable=False)
    available = Column(Boolean, default=False, nullable=False)
    content_hash = Column(String(64), nullable=True)
    row_count = Column(Integer, default=0, nullable=False)
    last_modified_at = Column(DateTime, nullable=True)
    last_synced_at = Column(DateTime, nullable=True)
    last_error = Column(Text, nullable=True)


class FinanceMovement(Base):
    __tablename__ = "finance_movements"
    __table_args__ = (UniqueConstraint("source_key", "external_id", name="uq_finance_movement_source_external"),)

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    source_key = Column(String(50), ForeignKey("finance_source_states.key", ondelete="CASCADE"), nullable=False, index=True)
    external_id = Column(String(255), nullable=False, index=True)
    company = Column(String(20), nullable=False, index=True)
    bank = Column(String(50), nullable=False, index=True)
    account_type = Column(String(100), nullable=True)
    account_nature = Column(String(50), nullable=True)
    account = Column(String(100), nullable=True)
    clabe = Column(String(40), nullable=True)
    currency = Column(String(10), nullable=False, default="MXN")
    operation_date = Column(Date, nullable=False, index=True)
    settlement_date = Column(Date, nullable=True)
    original_description = Column(Text, nullable=False)
    reference = Column(String(500), nullable=True)
    counterparty = Column(String(500), nullable=True)
    debit = Column(Numeric(16, 2), default=0, nullable=False)
    credit = Column(Numeric(16, 2), default=0, nullable=False)
    net_amount = Column(Numeric(16, 2), nullable=False, index=True)
    balance = Column(Numeric(16, 2), nullable=True)
    holder = Column(String(500), nullable=True)
    source_category = Column(String(255), nullable=True)
    source_subcategory = Column(String(255), nullable=True)
    category_override = Column(String(255), nullable=True, index=True)
    subcategory_override = Column(String(255), nullable=True)
    description_note = Column(Text, nullable=True)
    recurring = Column(Boolean, default=False, nullable=False)
    tax = Column(Boolean, default=False, nullable=False)
    payroll = Column(Boolean, default=False, nullable=False)
    requires_invoice = Column(Boolean, default=False, nullable=False)
    invoice_uuid = Column(String(64), nullable=True, index=True)
    invoice_reconciliation_status = Column(String(50), nullable=True, index=True)
    review_status = Column(String(50), nullable=True, index=True)
    statement_period = Column(String(20), nullable=True, index=True)
    source_filename = Column(String(500), nullable=True)
    source_page = Column(Integer, nullable=True)
    source_hash = Column(String(64), nullable=True, index=True)
    enrichment_updated_by = Column(String(320), nullable=True)
    enrichment_updated_at = Column(DateTime, nullable=True)
    indexed_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)


class FinanceRecurringDecision(Base):
    __tablename__ = "finance_recurring_decisions"

    fingerprint = Column(String(64), primary_key=True)
    company = Column(String(20), nullable=False, index=True)
    label = Column(String(500), nullable=False)
    status = Column(String(30), nullable=False, index=True)
    note = Column(Text, nullable=True)
    decided_by = Column(String(320), nullable=False)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow, nullable=False)


class FinanceInvoice(Base):
    __tablename__ = "finance_invoices"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    file_path = Column(Text, nullable=False, unique=True)
    file_hash = Column(String(64), nullable=False, index=True)
    file_type = Column(String(10), nullable=False)
    uuid = Column(String(64), nullable=True, index=True)
    issuer_rfc = Column(String(20), nullable=True, index=True)
    receiver_rfc = Column(String(20), nullable=True, index=True)
    issued_at = Column(DateTime, nullable=True, index=True)
    total = Column(Numeric(16, 2), nullable=True)
    currency = Column(String(10), nullable=True)
    payment_method = Column(String(50), nullable=True)
    status = Column(String(40), default="sin_conciliar", nullable=False, index=True)
    parse_error = Column(Text, nullable=True)
    indexed_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)


class FinanceInvoiceMatch(Base):
    __tablename__ = "finance_invoice_matches"
    __table_args__ = (UniqueConstraint("invoice_id", "movement_id", name="uq_finance_invoice_movement"),)

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    invoice_id = Column(String(36), ForeignKey("finance_invoices.id", ondelete="CASCADE"), nullable=False, index=True)
    movement_id = Column(String(36), ForeignKey("finance_movements.id", ondelete="CASCADE"), nullable=False, index=True)
    confidence = Column(Numeric(5, 2), nullable=True)
    status = Column(String(30), nullable=False, index=True)
    rationale = Column(Text, nullable=True)
    confirmed_by = Column(String(320), nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)


class FinanceProjection(Base):
    __tablename__ = "finance_projections"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    company = Column(String(20), nullable=False, index=True)
    due_date = Column(Date, nullable=False, index=True)
    concept = Column(String(500), nullable=False)
    amount = Column(Numeric(16, 2), nullable=False)
    scenario = Column(String(30), default="base", nullable=False, index=True)
    status = Column(String(30), default="activa", nullable=False, index=True)
    source = Column(String(50), default="manual", nullable=False)
    created_by = Column(String(320), nullable=False)
    created_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow, nullable=False)


class FinanceClassificationRule(Base):
    __tablename__ = "finance_classification_rules"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    name = Column(String(255), nullable=False)
    priority = Column(Integer, default=100, nullable=False, index=True)
    field = Column(String(50), nullable=False)
    operator = Column(String(30), nullable=False)
    value = Column(String(500), nullable=False)
    company = Column(String(20), nullable=True, index=True)
    category = Column(String(255), nullable=False)
    subcategory = Column(String(255), nullable=True)
    enabled = Column(Boolean, default=True, nullable=False, index=True)
    exclusion = Column(Boolean, default=False, nullable=False)
    created_by = Column(String(320), nullable=False)
    created_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow, nullable=False)


class FinanceRuleApplication(Base):
    __tablename__ = "finance_rule_applications"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    run_id = Column(String(36), nullable=False, index=True)
    rule_id = Column(String(36), ForeignKey("finance_classification_rules.id", ondelete="CASCADE"), nullable=False, index=True)
    movement_id = Column(String(36), ForeignKey("finance_movements.id", ondelete="CASCADE"), nullable=False, index=True)
    before_category = Column(String(255), nullable=True)
    before_subcategory = Column(String(255), nullable=True)
    before_review_status = Column(String(50), nullable=True)
    applied_by = Column(String(320), nullable=False)
    created_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)
    reverted_at = Column(DateTime, nullable=True)


class FinanceBudgetItem(Base):
    __tablename__ = "finance_budget_items"
    __table_args__ = (UniqueConstraint("company", "month", "category", name="uq_finance_budget_company_month_category"),)

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    company = Column(String(20), nullable=False, index=True)
    month = Column(Date, nullable=False, index=True)
    category = Column(String(255), nullable=False, index=True)
    amount = Column(Numeric(16, 2), nullable=False)
    created_by = Column(String(320), nullable=False)
    created_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow, nullable=False)


class FinanceIngestion(Base):
    __tablename__ = "finance_ingestions"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    source_key = Column(String(50), nullable=False, index=True)
    filename = Column(String(500), nullable=False)
    file_hash = Column(String(64), nullable=False, index=True)
    status = Column(String(30), nullable=False, index=True)
    row_count = Column(Integer, default=0, nullable=False)
    new_rows = Column(Integer, default=0, nullable=False)
    duplicate_rows = Column(Integer, default=0, nullable=False)
    error_detail = Column(Text, nullable=True)
    staging_path = Column(Text, nullable=True)
    backup_path = Column(Text, nullable=True)
    created_by = Column(String(320), nullable=False)
    created_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)
    published_at = Column(DateTime, nullable=True)
    reverted_at = Column(DateTime, nullable=True)


class Prospector(Base):
    __tablename__ = "prospectors"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    name = Column(String(255), nullable=False, index=True)
    normalized_name = Column(String(255), nullable=False, index=True)
    rfc = Column(String(20), nullable=True, unique=True, index=True)
    email = Column(String(320), nullable=True, index=True)
    additional_emails = Column(JSON, default=list, nullable=False)
    payment_scheme = Column(String(30), default="factura", nullable=False, index=True)
    invoice_required = Column(Boolean, default=True, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False, index=True)
    linked_username = Column(String(320), nullable=True, index=True)
    metadata_json = Column("metadata", JSON, default=dict, nullable=False)
    created_by = Column(String(320), nullable=False)
    created_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow, nullable=False)


class PolicyProspectorAssignment(Base):
    __tablename__ = "policy_prospector_assignments"
    __table_args__ = (
        UniqueConstraint(
            "policy_id", "prospector_id", "effective_from", "source",
            name="uq_policy_prospector_assignment_source",
        ),
    )

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    policy_id = Column(String(36), ForeignKey("policies.id", ondelete="CASCADE"), nullable=False, index=True)
    prospector_id = Column(String(36), ForeignKey("prospectors.id", ondelete="CASCADE"), nullable=False, index=True)
    commission_rate = Column(Numeric(9, 6), nullable=False)
    effective_from = Column(Date, nullable=False, index=True)
    effective_to = Column(Date, nullable=True, index=True)
    source = Column(String(50), default="manual", nullable=False, index=True)
    is_active = Column(Boolean, default=True, nullable=False, index=True)
    metadata_json = Column("metadata", JSON, default=dict, nullable=False)
    created_by = Column(String(320), nullable=False)
    created_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow, nullable=False)


class ProspectorCommissionPeriod(Base):
    __tablename__ = "prospector_commission_periods"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    month = Column(Date, nullable=False, unique=True, index=True)
    status = Column(String(30), default="borrador", nullable=False, index=True)
    currency = Column(String(10), default="MXN", nullable=False)
    utility_coefficient = Column(Numeric(9, 6), default=0.91, nullable=False)
    vat_rate = Column(Numeric(9, 6), default=0.16, nullable=False)
    created_by = Column(String(320), nullable=False)
    closed_by = Column(String(320), nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)
    closed_at = Column(DateTime, nullable=True)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow, nullable=False)


class ProspectorOpeningBalance(Base):
    __tablename__ = "prospector_opening_balances"
    __table_args__ = (
        UniqueConstraint("period_id", "prospector_id", name="uq_prospector_opening_balance"),
    )

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    period_id = Column(String(36), ForeignKey("prospector_commission_periods.id", ondelete="CASCADE"), nullable=False, index=True)
    prospector_id = Column(String(36), ForeignKey("prospectors.id", ondelete="CASCADE"), nullable=False, index=True)
    amount = Column(Numeric(16, 2), nullable=False)
    notes = Column(Text, nullable=True)
    created_by = Column(String(320), nullable=False)
    created_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow, nullable=False)


class ProspectorCommissionBatch(Base):
    __tablename__ = "prospector_commission_batches"
    __table_args__ = (
        UniqueConstraint("period_id", "source", "file_hash", name="uq_prospector_commission_batch_file"),
    )

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    period_id = Column(String(36), ForeignKey("prospector_commission_periods.id", ondelete="CASCADE"), nullable=False, index=True)
    source = Column(String(30), nullable=False, index=True)
    filename = Column(String(500), nullable=False)
    file_hash = Column(String(64), nullable=False, index=True)
    currency = Column(String(10), default="MXN", nullable=False)
    status = Column(String(30), default="cargado", nullable=False, index=True)
    raw_row_count = Column(Integer, default=0, nullable=False)
    consolidated_row_count = Column(Integer, default=0, nullable=False)
    exception_count = Column(Integer, default=0, nullable=False)
    created_by = Column(String(320), nullable=False)
    created_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)


class ProspectorCommissionLine(Base):
    __tablename__ = "prospector_commission_lines"
    __table_args__ = (
        UniqueConstraint("batch_id", "source_key", name="uq_prospector_commission_line_source"),
    )

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    batch_id = Column(String(36), ForeignKey("prospector_commission_batches.id", ondelete="CASCADE"), nullable=False, index=True)
    source_key = Column(String(255), nullable=False)
    policy_id = Column(String(36), ForeignKey("policies.id"), nullable=True, index=True)
    policy_number = Column(String(100), nullable=False, index=True)
    receipt_number = Column(String(100), nullable=True, index=True)
    insurer_id = Column(String(50), nullable=False, index=True)
    branch = Column(String(50), nullable=True, index=True)
    movement_date = Column(Date, nullable=True, index=True)
    source_commission = Column(Numeric(16, 4), nullable=False)
    currency = Column(String(10), default="MXN", nullable=False)
    status = Column(String(30), default="pendiente_asignacion", nullable=False, index=True)
    exception_reason = Column(Text, nullable=True)
    raw_payload = Column(JSON, default=dict, nullable=False)
    created_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)


class ProspectorCommissionAllocation(Base):
    __tablename__ = "prospector_commission_allocations"
    __table_args__ = (
        UniqueConstraint("line_id", "prospector_id", name="uq_prospector_commission_allocation"),
    )

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    line_id = Column(String(36), ForeignKey("prospector_commission_lines.id", ondelete="CASCADE"), nullable=False, index=True)
    prospector_id = Column(String(36), ForeignKey("prospectors.id"), nullable=False, index=True)
    assignment_id = Column(String(36), ForeignKey("policy_prospector_assignments.id"), nullable=True, index=True)
    commission_rate = Column(Numeric(9, 6), nullable=False)
    utility_coefficient = Column(Numeric(9, 6), nullable=False)
    vat_rate = Column(Numeric(9, 6), nullable=False)
    life_divisor = Column(Numeric(9, 6), default=1, nullable=False)
    commission_amount = Column(Numeric(16, 2), nullable=False)
    vat_amount = Column(Numeric(16, 2), nullable=False)
    total_amount = Column(Numeric(16, 2), nullable=False)
    calculation_json = Column("calculation", JSON, default=dict, nullable=False)
    created_at = Column(DateTime, default=datetime.datetime.utcnow, nullable=False)


# Helper block to create local SQLite database for development
def create_all_tables():
    """Initializes the database schema."""
    Base.metadata.create_all(bind=engine)

if __name__ == "__main__":
    print("Initializing local development database tables...")
    create_all_tables()
    print("Database tables initialized successfully!")


class AgentStatement(Base):
    __tablename__ = 'agent_statements'
    __table_args__ = (UniqueConstraint('period_id', 'prospector_id', name='uq_agent_statement_period_prospector'),)
    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    period_id = Column(String(36), ForeignKey('prospector_commission_periods.id'), nullable=False, index=True)
    prospector_id = Column(String(36), ForeignKey('prospectors.id'), nullable=False, index=True)
    month = Column(Date, nullable=False, index=True)
    currency = Column(String(10), nullable=False, default='MXN')
    status = Column(String(30), nullable=False, default='pendiente')
    recipient = Column(String(320), nullable=False, default='')
    lines = Column(JSON, nullable=False, default=list)
    adjustments = Column(JSON, nullable=False, default=list)
    carry = Column(JSON, nullable=False, default=list)
    own_amount = Column(Numeric(16, 2), nullable=False, default=0)
    total_amount = Column(Numeric(16, 2), nullable=False, default=0)
    notes = Column(Text, nullable=False, default='')
    revision = Column(Integer, nullable=False, default=1)
    history = Column(JSON, nullable=False, default=list)
    delivery_state = Column(String(30), nullable=False, default='')
    delivery_error = Column(Text, nullable=True)
    sent_at = Column(DateTime, nullable=True)
    paid_at = Column(DateTime, nullable=True)
    created_by = Column(String(320), nullable=False)
    created_at = Column(DateTime, nullable=False, default=datetime.datetime.utcnow)
    updated_at = Column(DateTime, nullable=False, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow)


class PlautoAction(Base):
    __tablename__ = 'plauto_actions'

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    username = Column(String(320), nullable=False, index=True)
    client_id = Column(String(36), ForeignKey('clients.id'), nullable=False)
    payload = Column(JSON, nullable=False)
    status = Column(String(30), nullable=False, default='pending')
    expires_at = Column(DateTime, nullable=False)
    created_at = Column(DateTime, nullable=False, default=datetime.datetime.utcnow)


class CampaignSurveyResponse(Base):
    __tablename__ = "campaign_survey_responses"
    __table_args__ = (UniqueConstraint("campaign_id", "recipient_key", name="uq_survey_recipient"),)
    id = Column(String(64), primary_key=True)
    campaign_id = Column(String(36), ForeignKey("campaigns.id"), nullable=False, index=True)
    recipient_key = Column(String(500), nullable=False)
    recipient_name = Column(String(500), nullable=False)
    is_test = Column(Boolean, nullable=False, default=False)
    questionnaire = Column(JSON, nullable=False)
    answers = Column(JSON, nullable=True)
    expires_at = Column(DateTime, nullable=False)
    submitted_at = Column(DateTime, nullable=True)


class AgentCommunicationPreference(Base):
    __tablename__ = 'agent_communication_preferences'
    agent_key = Column(String(160), primary_key=True)
    agent_name = Column(String(500), nullable=False)
    emails = Column(JSON, nullable=False, default=list)
    enabled = Column(Boolean, nullable=False, default=True)
    history = Column(JSON, nullable=False, default=list)
    updated_at = Column(DateTime, nullable=False, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow)


class MesaCase(Base):
    """Preparatory movement; review is independent of insurer acceptance."""
    __tablename__ = 'mesa_cases'
    id = Column(String(36), primary_key=True)
    created_by = Column(String(320), nullable=False)
    agent_rfc = Column(String(20), nullable=False, index=True)
    promotoria = Column(String(100), nullable=False, index=True)
    status = Column(String(30), nullable=False, default='draft')
    revision = Column(Integer, nullable=False, default=1)
    data = Column(JSON, nullable=False, default=dict)
    documents = Column(JSON, nullable=False, default=list)
    history = Column(JSON, nullable=False, default=list)
    folder_id = Column(String(200), nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.datetime.utcnow)
    updated_at = Column(DateTime, nullable=False, default=datetime.datetime.utcnow)


class ContactEvent(Base):
    """Immutable manual interactions and accepted CRM dispatches."""
    __tablename__ = "contact_events"
    __table_args__ = (Index("ix_contact_timeline", "client_id", "occurred_at", "id"),)
    id = Column(String(80), primary_key=True)
    client_id = Column(String(36), ForeignKey("clients.id"), nullable=False)
    policy_number = Column(String(100), nullable=False, index=True)
    branch = Column(String(12), nullable=False)
    username = Column(String(255), nullable=False)
    occurred_at = Column(DateTime, nullable=False)
    recorded_at = Column(DateTime, nullable=False, default=datetime.datetime.utcnow)
    source = Column(String(30), nullable=False)
    details = Column(JSON, nullable=False)
    fingerprint = Column(String(64), nullable=False)


class AIConfig(Base):
    __tablename__ = 'ai_configs'
    revision = Column(Integer, primary_key=True, autoincrement=False)
    username = Column(String(255), nullable=False)
    created_at = Column(DateTime, nullable=False)
    settings = Column(JSON, nullable=False)
    live_since = Column(DateTime, nullable=True)
    history_before = Column(DateTime, nullable=True)


class AIRun(Base):
    __tablename__ = 'ai_runs'
    id = Column(String(64), primary_key=True)
    revision = Column(Integer, ForeignKey('ai_configs.revision'), nullable=False)
    created_at = Column(DateTime, nullable=False, index=True)
    thread = Column(String(64), nullable=False, index=True)
    source_ids = Column(JSON, nullable=False)
    historical = Column(Boolean, nullable=False)
    state = Column(String(32), nullable=False)
    version = Column(String(32), nullable=False)
    result = Column(JSON, nullable=True)
    usage = Column(JSON, nullable=False)
    reserved = Column(Numeric(14,9), nullable=False)
    feedback = Column(JSON, nullable=True)


class ContactCase(Base):
    """One operational task per request. Keep the original messages in Contacto."""
    __tablename__ = 'contact_cases'
    task_id = Column(String(36), ForeignKey('tasks.id'), primary_key=True)
    task = relationship('Task')
    client_id = Column(String(36), ForeignKey('clients.id'), nullable=False, index=True)
    policy_number = Column(String(100), nullable=False)
    intent = Column(String(40), nullable=False)
    active_key = Column(String(64), unique=True, nullable=True)
    revision = Column(Integer, nullable=False, default=1)
    __mapper_args__ = {'version_id_col': revision}
