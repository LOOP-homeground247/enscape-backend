from typing import Any

from pydantic import BaseModel, Field


class RecognitionResult(BaseModel):
    doc: str = "미확인"
    tax: str = "unknown"
    aiNote: str = ""
    values: dict[str, Any] = Field(default_factory=dict)
    states: dict[str, str] = Field(default_factory=dict)


class RecognitionImage(BaseModel):
    mimeType: str
    name: str
    base64: str


class RecognitionItem(RecognitionResult):
    image: RecognitionImage | None = None


class RecognitionBatch(BaseModel):
    items: list[RecognitionItem]


class ReceiptSubmitResult(BaseModel):
    id: str
    status: str
    issues: list[str]
    netAmount: int | float | None
    submittedAt: str


class ReceiptListItem(BaseModel):
    id: str
    merchant: str
    date: str
    sub: str
    total: int | float | None
    status: str
    submittedAt: str


class ReceiptList(BaseModel):
    items: list[ReceiptListItem]


class AmountSuggestion(BaseModel):
    field: str
    value: str
    source: str
    formula: str
    dependencies: list[str]
    requiresConfirmation: bool


class AmountValidateRequest(BaseModel):
    currency: str = "KRW"
    tax: str = "unknown"
    tax_type: str | None = None
    compositionComplete: bool = False
    composition_complete: bool | None = None
    samePaymentScope: bool = True
    same_payment_scope: bool | None = None
    values: dict[str, Any] = Field(default_factory=dict)
    states: dict[str, str] = Field(default_factory=dict)
    fieldChecks: dict[str, bool] = Field(default_factory=dict)
    amounts: dict[str, Any] | None = None


class AmountValidateResult(BaseModel):
    currency: str
    validationStatus: str
    difference: str | None
    independentlyVerified: bool
    suggestions: list[AmountSuggestion]
    netAmount: str | None
    expenseAmount: str | None
    expenseStatus: str | None
    warnings: list[str]
    message: str
    blocksProceed: bool
