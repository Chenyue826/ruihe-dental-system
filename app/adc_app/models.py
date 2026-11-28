from datetime import date, datetime
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
Key = Annotated[str, StringConstraints(strip_whitespace=True, min_length=8, max_length=100)]


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Login(Model):
    username: Annotated[str, StringConstraints(min_length=1, max_length=80)]
    password: Annotated[str, StringConstraints(min_length=1, max_length=200)]


class PasswordChange(Model):
    old_password: str
    new_password: Annotated[str, StringConstraints(min_length=12, max_length=200)]


class PatientInput(Model):
    clinic_id: int
    name: Short
    birth_date: date
    sex: Literal["女", "男", "未说明"] = "未说明"
    billing_address: Text
    phone: Annotated[str, StringConstraints(min_length=6, max_length=30)]
    email: Annotated[str, StringConstraints(max_length=150)] = ""
    emergency_name: Short
    emergency_phone: Annotated[str, StringConstraints(min_length=6, max_length=30)]
    allergy_reviewed: bool
    allergies: list[Short] = Field(default_factory=list, max_length=20)
    record_version: int | None = None
    request_key: Key


class AllergyInput(Model):
    reviewed: bool
    allergies: list[Short] = Field(default_factory=list, max_length=20)
    record_version: int
    request_key: Key


class AppointmentInput(Model):
    clinic_id: int
    patient_id: int
    dentist_id: int
    operatory_id: int
    chair_id: int | None = None
    starts_at: datetime
    duration_minutes: int = Field(ge=5, le=240, multiple_of=5)
    chief_complaint: Text
    special_need: str = Field(default="", max_length=1000)
    request_key: Key


class EventInput(Model):
    reason: Text
    initiator: Literal["PATIENT", "CLINIC"] = "PATIENT"
    request_key: Key


class RescheduleInput(AppointmentInput):
    reason: Text
    initiator: Literal["PATIENT", "CLINIC"] = "PATIENT"


class KeyInput(Model):
    request_key: Key


class DraftItem(Model):
    treatment_id: int
    quantity_milli: int = Field(ge=1, le=1000000)
    location: Short = "全口"


class DraftInput(Model):
    expected_revision: int = Field(ge=0)
    items: list[DraftItem] = Field(max_length=100)
    note: str = Field(default="", max_length=6000)
    request_key: Key


class ConfirmTreatment(Model):
    expected_revision: int
    ended_at: datetime
    request_key: Key


class AmendmentItem(Model):
    line_id: int
    quantity_milli: int = Field(ge=1, le=1000000)
    void: bool = False


class AmendTreatment(Model):
    expected_revision: int
    items: list[AmendmentItem] = Field(min_length=1, max_length=100)
    reason: Text
    note: str = Field(default="", max_length=6000)
    request_key: Key


class InvoiceInput(Model):
    reason: Text = "首次出单"
    request_key: Key


class PaymentInput(Model):
    amount_cents: int = Field(gt=0, le=100000000)
    channel: Literal["现金", "银行卡", "微信", "支付宝", "银行转账"]
    evidence_no: Short
    confirmed: bool = True
    request_key: Key


class RefundInput(PaymentInput):
    original_entry_id: int
    reason: Text


class VerifyPayment(Model):
    outcome: Literal["CONFIRMED", "REJECTED"]
    reason: Text
    request_key: Key


class CatalogInput(Model):
    treatment_code: Short
    name: Short
    category: Short
    unit_name: Short
    duration_minutes: int = Field(ge=5, le=240)
    unit_price_cents: int = Field(ge=0, le=100000000)
    active: bool = True
    reason: Text = "目录维护"
    request_key: Key


class ScheduleInput(Model):
    dentist_id: int
    clinic_id: int
    starts_at: datetime
    ends_at: datetime
    request_key: Key


class ChairInput(Model):
    operatory_id: int
    name: Short
    active: bool = True
    cleanup_minutes: int = Field(default=0, ge=0, le=60, multiple_of=5)
    request_key: Key


class ChairBlockInput(Model):
    starts_at: datetime
    ends_at: datetime
    reason: Text
    request_key: Key


class ReleaseBlockInput(Model):
    reason: Text
    request_key: Key


class DentistInput(Model):
    employee_no: Short
    name: Short
    birth_date: date
    home_address: Text
    phone: Short
    email: str = Field(default="", max_length=150)
    request_key: Key


class QualificationInput(Model):
    qualification_id: int
    proof_reference: Text
    reason: Text = "首次核验"
    request_key: Key


class ClinicInput(Model):
    clinic_code: Short
    name: Short
    postal_address: Text
    supervisor_name: Short
    phone: Short
    email: str = Field(default="", max_length=150)
    area_m2: float = Field(gt=0, le=100000)
    request_key: Key


class OperatoryInput(Model):
    clinic_id: int
    name: Short
    active: bool = True
    request_key: Key


class Allocation(Model):
    dentist_id: int
    amount_cents: int = Field(ge=0, le=1000000000)
    basis: Text


class CostInput(Model):
    clinic_id: int
    cost_kind: Literal["SUPPLIES", "OPERATING"]
    quarter_start: date
    occurred_on: date
    source_reference: Text
    amount_cents: int = Field(ge=0, le=1000000000)
    verified: bool
    allocations: list[Allocation] = Field(min_length=1, max_length=100)
    request_key: Key


class QuarterConfirm(Model):
    acknowledge_complete: Literal[True]
    request_key: Key


class UserInput(Model):
    login_name: Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9_.-]{3,40}$")]
    display_name: Short
    password: Annotated[str, StringConstraints(min_length=12, max_length=200)]
    role: Literal["front", "dentist", "finance", "manager", "executive", "admin"]
    dentist_id: int | None = None
    clinic_ids: list[int] = Field(min_length=1, max_length=100)
    request_key: Key


class UserEnabled(Model):
    enabled: bool
    request_key: Key


class UserAccess(Model):
    role: Literal["front", "dentist", "finance", "manager", "executive", "admin"]
    dentist_id: int | None = None
    clinic_ids: list[int] = Field(min_length=1, max_length=100)
    request_key: Key


class SettingsInput(Model):
    cross_clinic_buffer_minutes: int = Field(ge=0, le=180)
    no_show_grace_minutes: int = Field(ge=0, le=180)
    request_key: Key


class PasswordReset(Model):
    password: Annotated[str, StringConstraints(min_length=12, max_length=200)]
    reason: Text
    request_key: Key


class BackupPolicy(Model):
    enabled: bool
    interval_hours: int = Field(ge=1, le=168)
    keep_count: int = Field(ge=3, le=100)
    request_key: Key
