from django.urls import path

from .views import (
    ParticipantDetailView,
    ParticipantListView,
    ParticipantTransactionsView,
    StellarStatusView,
    StellarPaymentCreateView,
    StellarTransactionDetailView,
    StellarTransactionListView,
)

urlpatterns = [
    path("status/", StellarStatusView.as_view(), name="stellar-status"),
    path("participants/", ParticipantListView.as_view(), name="stellar-participant-list"),
    path("participants/<int:pk>/", ParticipantDetailView.as_view(), name="stellar-participant-detail"),
    path("participants/<int:pk>/transactions/", ParticipantTransactionsView.as_view(), name="stellar-participant-transactions"),
    path("transactions/", StellarTransactionListView.as_view(), name="stellar-transaction-list"),
    path("transactions/<int:pk>/", StellarTransactionDetailView.as_view(), name="stellar-transaction-detail"),
    path("transactions/send/", StellarPaymentCreateView.as_view(), name="stellar-payment-create"),
]
