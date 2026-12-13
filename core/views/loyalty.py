# core/views/loyalty.py
import json
import logging
import os

from django.conf import settings
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import Q
from django.http import JsonResponse
from django.views import View
from django.views.decorators.http import require_POST
from django.views.generic import (
    DetailView,
    ListView,
)

from ..models import LoyaltyCard
from ..utils.barcode_generator import BarcodeGenerator
from .helpers import is_family

logger = logging.getLogger(__name__)



# ===========================================================================
# LOYALTY CARDS

# ===========================================================================

class LoyaltyCardListView(LoginRequiredMixin, ListView):
    model = LoyaltyCard
    template_name = 'core/loyalty_cards_list.html'
    context_object_name = 'cards'

    def _family_user_ids(self):
        user = self.request.user
        ids = set()
        if is_family(user):
            for fm in user.family_profile.linked_members.all():
                ids.add(fm.user_id)
        for membership in user.family_memberships.select_related('family_profile').all():
            ids.add(membership.family_profile.user_id)
            for fm in membership.family_profile.linked_members.exclude(user=user):
                ids.add(fm.user_id)
        return ids

    def get_queryset(self):
        user = self.request.user
        own = Q(user=user)
        family_ids = self._family_user_ids()
        if family_ids:
            shared = Q(user_id__in=family_ids, shared_with_family=True)
            return LoyaltyCard.objects.filter(own | shared).select_related('user')
        return LoyaltyCard.objects.filter(own)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['is_family'] = is_family(self.request.user)
        ctx['has_family'] = ctx['is_family'] or self.request.user.family_memberships.exists()
        return ctx


class LoyaltyCardDetailView(LoginRequiredMixin, DetailView):
    model = LoyaltyCard
    template_name = 'core/loyalty_card_detail.html'
    context_object_name = 'card'

    def _allowed_user_ids(self):
        user = self.request.user
        ids = {user.id}
        if is_family(user):
            for fm in user.family_profile.linked_members.all():
                ids.add(fm.user_id)
        for membership in user.family_memberships.select_related('family_profile').all():
            ids.add(membership.family_profile.user_id)
            for fm in membership.family_profile.linked_members.exclude(user=user):
                ids.add(fm.user_id)
        return ids

    def get_queryset(self):
        user = self.request.user
        allowed_ids = self._allowed_user_ids()
        own = Q(user=user)
        shared = Q(user_id__in=allowed_ids, shared_with_family=True)
        return LoyaltyCard.objects.filter(own | shared).select_related('user')

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['is_owner'] = self.object.user_id == self.request.user.id
        ctx['has_family'] = is_family(self.request.user) or self.request.user.family_memberships.exists()
        return ctx


class LoyaltyCardCreateView(LoginRequiredMixin, View):
    def post(self, request):
        try:
            data = json.loads(request.body)
            store_name = data.get('store_name', '').strip()
            card_number = data.get('card_number', '').strip()
            barcode_type = data.get('barcode_type', 'code128')
            notes = data.get('notes', '').strip()
            if not store_name or not card_number:
                return JsonResponse({'success': False, 'error': 'Store name and card number are required'}, status=400)
            barcode_file, detected_type = BarcodeGenerator.generate_barcode(card_number, barcode_type)
            card = LoyaltyCard(
                user=request.user, store_name=store_name,
                card_number=card_number, barcode_type=detected_type, notes=notes,
            )
            if os.environ.get('USE_S3', 'False') == 'True':
                try:
                    import re
                    from unicodedata import normalize

                    import boto3
                    s3_client = boto3.client(
                        's3',
                        aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
                        aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
                        endpoint_url=settings.AWS_S3_ENDPOINT_URL,
                        region_name=settings.AWS_S3_REGION_NAME,
                        config=boto3.session.Config(s3={'addressing_style': 'path'}),
                    )
                    safe_store_name = normalize('NFKD', store_name).encode('ASCII', 'ignore').decode('ASCII')
                    safe_store_name = re.sub(r'[^\w\s-]', '', safe_store_name).replace(' ', '_')
                    filename = f"{safe_store_name}_{card_number}.png"
                    s3_path = f'barcodes/{filename}'
                    s3_client.put_object(
                        Bucket=settings.AWS_STORAGE_BUCKET_NAME, Key=s3_path,
                        Body=barcode_file.read(), ContentType='image/png',
                    )
                    card.barcode_image = s3_path
                    logger.info(f"Barcode uploaded to S3: {s3_path}")
                except Exception as e:
                    logger.error(f"Barcode upload failed: {e}")
                    return JsonResponse({'success': False, 'error': 'Failed to upload barcode'}, status=500)
            else:
                filename = f"{store_name.replace(' ', '_')}_{card_number}.png"
                local_path = os.path.join('barcodes', filename)
                full_path = os.path.join(settings.MEDIA_ROOT, local_path)
                os.makedirs(os.path.dirname(full_path), exist_ok=True)
                with open(full_path, 'wb') as f:
                    f.write(barcode_file.read())
                card.barcode_image = local_path.replace('\\', '/')
                logger.info(f"Barcode saved locally: {local_path}")
            card.save()
            return JsonResponse({
                'success': True,
                'card': {'id': card.id, 'store_name': card.store_name, 'barcode_url': card.get_barcode_url()},
            })
        except Exception as e:
            logger.error(f"Error creating loyalty card: {e}")
            return JsonResponse({'success': False, 'error': str(e)}, status=500)


class LoyaltyCardDeleteView(LoginRequiredMixin, View):
    def post(self, request, pk):
        try:
            card = LoyaltyCard.objects.get(pk=pk, user=request.user)
            if card.barcode_image:
                try:
                    import boto3
                    s3_client = boto3.client(
                        's3',
                        endpoint_url=settings.AWS_S3_ENDPOINT_URL,
                        aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
                        aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
                        region_name=settings.AWS_S3_REGION_NAME,
                        config=boto3.session.Config(s3={'addressing_style': 'path'}),
                    )
                    s3_client.delete_object(Bucket=settings.AWS_STORAGE_BUCKET_NAME, Key=card.barcode_image)
                    logger.info(f"Deleted barcode from S3: {card.barcode_image}")
                except Exception as s3_error:
                    logger.warning(f"Failed to delete barcode from S3: {str(s3_error)}")
            card.delete()
            return JsonResponse({'success': True, 'message': 'Card deleted successfully'})
        except LoyaltyCard.DoesNotExist:
            return JsonResponse({'success': False, 'error': 'Card not found'}, status=404)
        except Exception as e:
            logger.error(f"Error deleting card: {str(e)}", exc_info=True)
            return JsonResponse({'success': False, 'error': 'Error deleting card'}, status=500)


class LoyaltyCardToggleSharingView(LoginRequiredMixin, View):
    def post(self, request, pk):
        try:
            card = LoyaltyCard.objects.get(pk=pk, user=request.user)
            card.shared_with_family = not card.shared_with_family
            card.save(update_fields=['shared_with_family'])
            return JsonResponse({'success': True, 'shared': card.shared_with_family})
        except LoyaltyCard.DoesNotExist:
            return JsonResponse({'success': False, 'error': 'Card not found'}, status=404)


@require_POST
def validate_barcode(request):
    try:
        data = json.loads(request.body)
        code = data.get('code', '')
        barcode_type = data.get('barcode_type', 'code128')
        is_valid = BarcodeGenerator.validate_code(code, barcode_type)
        return JsonResponse({
            'valid': is_valid,
            'message': 'Valid code' if is_valid else 'Invalid code for this format',
        })
    except Exception as e:
        return JsonResponse({'valid': False, 'message': str(e)}, status=400)
