"""Views for the core app, split by domain. Re-exported here so `core.urls` can keep using `views.XxxView`."""

from .analytics import (
    AnalyticsView,
)
from .auth import (
    CustomLoginView,
    RegisterView,
    logout_view,
)
from .categories import (
    CategoryCreateView,
    CategoryDeleteView,
    CategoryListView,
    CategoryUpdateView,
)
from .dashboard import (
    DashboardView,
)
from .loyalty import (
    LoyaltyCardCreateView,
    LoyaltyCardDeleteView,
    LoyaltyCardDetailView,
    LoyaltyCardListView,
    LoyaltyCardToggleSharingView,
    validate_barcode,
)
from .recurring import (
    RecurringTransactionDeleteView,
    RecurringTransactionsView,
    RecurringTransactionUpdateView,
)
from .settings import (
    AddFamilyMemberView,
    EnableFamilyModeView,
    RemoveFamilyMemberView,
    SettingsView,
    SwitchAccountView,
    SwitchBackView,
    SyncFamilyTransactionsView,
)
from .transactions import (
    BulkDeleteTransactionsView,
    ExportTransactionsView,
    ImportTransactionsView,
    TransactionCreateView,
    TransactionDeleteView,
    TransactionListView,
    TransactionUpdateView,
)

__all__ = [
    "CustomLoginView",
    "RegisterView",
    "logout_view",
    "DashboardView",
    "TransactionListView",
    "TransactionCreateView",
    "TransactionUpdateView",
    "TransactionDeleteView",
    "ExportTransactionsView",
    "ImportTransactionsView",
    "BulkDeleteTransactionsView",
    "CategoryListView",
    "CategoryCreateView",
    "CategoryUpdateView",
    "CategoryDeleteView",
    "RecurringTransactionsView",
    "RecurringTransactionUpdateView",
    "RecurringTransactionDeleteView",
    "LoyaltyCardListView",
    "LoyaltyCardDetailView",
    "LoyaltyCardCreateView",
    "LoyaltyCardDeleteView",
    "LoyaltyCardToggleSharingView",
    "validate_barcode",
    "AnalyticsView",
    "SettingsView",
    "EnableFamilyModeView",
    "AddFamilyMemberView",
    "RemoveFamilyMemberView",
    "SwitchAccountView",
    "SyncFamilyTransactionsView",
    "SwitchBackView",
]
