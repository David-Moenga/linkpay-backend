from decimal import Decimal, InvalidOperation

from django.db.models import Q
from rest_framework import generics, status
from rest_framework.permissions import AllowAny, IsAdminUser
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Participant, StellarTransaction
from .serializers import (
    ParticipantDetailSerializer,
    ParticipantSerializer,
    StellarTransactionSerializer,
)
from .service import EXPLORER_BASE, FRIENDBOT_URL, HORIZON_URL, NETWORK_NAME, NETWORK_PASSPHRASE


class StellarStatusView(APIView):
    """Public status: network, horizon, explorer, counts."""

    permission_classes = [AllowAny]

    def get(self, request):
        return Response(
            {
                "network": NETWORK_NAME,
                "network_passphrase": NETWORK_PASSPHRASE,
                "horizon_url": HORIZON_URL,
                "friendbot_url": FRIENDBOT_URL,
                "explorer_base": EXPLORER_BASE,
                "participants": Participant.objects.count(),
                "stellar_transactions": StellarTransaction.objects.count(),
                "successful_transactions": StellarTransaction.objects.filter(
                    status=StellarTransaction.Status.SUCCESSFUL
                ).count(),
            }
        )


class ParticipantListView(generics.ListAPIView):
    permission_classes = [AllowAny]
    serializer_class = ParticipantSerializer
    queryset = Participant.objects.all()
    pagination_class = None


class ParticipantDetailView(generics.RetrieveAPIView):
    permission_classes = [AllowAny]
    serializer_class = ParticipantDetailSerializer
    queryset = Participant.objects.all()
    pagination_class = None


class ParticipantTransactionsView(generics.ListAPIView):
    permission_classes = [AllowAny]
    serializer_class = StellarTransactionSerializer
    pagination_class = None

    def get_queryset(self):
        pk = self.kwargs["pk"]
        return StellarTransaction.objects.filter(
            Q(source_participant_id=pk) | Q(destination_participant_id=pk)
        )


class StellarTransactionListView(generics.ListAPIView):
    permission_classes = [AllowAny]
    serializer_class = StellarTransactionSerializer
    queryset = StellarTransaction.objects.all()
    pagination_class = None


class StellarTransactionDetailView(generics.RetrieveAPIView):
    permission_classes = [AllowAny]
    serializer_class = StellarTransactionSerializer
    queryset = StellarTransaction.objects.all()
    pagination_class = None


class StellarPaymentCreateView(APIView):
    """Initiate a real Stellar Testnet payment (SRS FR-16).

    Admin-only. Source must be a LinkPay-controlled (funded) Stellar account;
    the secret is decrypted server-side only for signing. Records a
    StellarTransaction with transaction hash + explorer evidence.
    """

    permission_classes = [IsAdminUser]

    def post(self, request):
        from .service import record_payment

        data = request.data
        try:
            amount = Decimal(str(data.get("amount")))
        except (InvalidOperation, TypeError, ValueError):
            return Response({"detail": "Invalid amount."}, status=status.HTTP_400_BAD_REQUEST)
        if amount <= 0:
            return Response({"detail": "Amount must be positive."}, status=status.HTTP_400_BAD_REQUEST)

        source_participant = None
        if data.get("source_participant"):
            source_participant = Participant.objects.filter(pk=data["source_participant"]).first()
        source_account = (
            source_participant.stellar_account
            if source_participant and source_participant.stellar_account
            else None
        )
        if source_account is None:
            return Response(
                {"detail": "source_participant with a funded Stellar account is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        destination_participant = None
        if data.get("destination_participant"):
            destination_participant = Participant.objects.filter(pk=data["destination_participant"]).first()

        if destination_participant and destination_participant.stellar_account:
            destination_public_key = destination_participant.stellar_account.public_key
        else:
            destination_public_key = data.get("destination_account", "")
        if not destination_public_key:
            return Response({"detail": "destination required."}, status=status.HTTP_400_BAD_REQUEST)

        memo = str(data.get("memo", ""))[:28]
        tx = record_payment(
            source_account_obj=source_account,
            destination_public_key=destination_public_key,
            destination_participant=destination_participant,
            source_participant=source_participant,
            amount=amount,
            memo=memo,
            description=str(data.get("description", "")),
        )
        serializer = StellarTransactionSerializer(tx)
        code = status.HTTP_201_CREATED if tx.status == StellarTransaction.Status.SUCCESSFUL else status.HTTP_400_BAD_REQUEST
        return Response(serializer.data, status=code)
