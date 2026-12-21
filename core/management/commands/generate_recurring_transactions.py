from datetime import timedelta

from dateutil.relativedelta import relativedelta
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from core.models import Transaction


def next_occurrence(current_date, interval, recurrence_days=None):
    """Return the next occurrence date after current_date for the given interval."""
    if interval == Transaction.WEEKLY:
        return current_date + timedelta(days=7)
    elif interval == Transaction.ANNUALLY:
        return current_date + relativedelta(years=1)
    elif interval == Transaction.CUSTOM:
        return current_date + timedelta(days=recurrence_days or 30)
    else:  # monthly (default)
        return current_date + relativedelta(months=1)


def resolve_member_key(family_profile, raw):
    """Map a member name (or raw 'member_1'/'member_2' key) to a paid_by value.

    Returns None when the value matches neither member of the profile.
    """
    value = (raw or '').strip().lower()
    if not value:
        return None
    if value in (Transaction.MEMBER_1, Transaction.MEMBER_2):
        return value
    if value == (family_profile.member_1 or '').strip().lower():
        return Transaction.MEMBER_1
    if value == (family_profile.member_2 or '').strip().lower():
        return Transaction.MEMBER_2
    return None


def paid_by_for_copy(master, override=None):
    """Return the paid_by value a generated copy of `master` must carry.

    Non-family accounts never use paid_by. Family accounts inherit the master's
    own value unless an explicit override is supplied.
    """
    family_profile = getattr(master.user, 'family_profile', None)
    if family_profile is None:
        return None

    if override:
        key = resolve_member_key(family_profile, override)
        if key is None:
            raise CommandError(
                f'--paid-by "{override}" does not match either member of '
                f'{family_profile} (user {master.user.username}). '
                f'Use "{family_profile.member_1}", "{family_profile.member_2}", '
                f'"member_1" or "member_2".'
            )
        return key

    return master.paid_by


class Command(BaseCommand):
    help = 'Generate all due recurring transactions up to today'

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Show what would be done without creating transactions',
        )
        parser.add_argument(
            '--paid-by',
            dest='paid_by',
            default=None,
            help=(
                'Family accounts only: attribute every generated copy to this member, '
                'given as the member name configured in the family profile or as '
                '"member_1"/"member_2". Defaults to inheriting the master transaction\'s '
                'own paid_by.'
            ),
        )

    def handle(self, *args, **options):
        dry_run = options['dry_run']
        paid_by_override = options.get('paid_by')
        today = timezone.now().date()

        self.stdout.write(self.style.SUCCESS(f'\n🔄 Generating recurring transactions up to {today}\n'))

        recurring_transactions = Transaction.objects.filter(
            is_recurring=True
        ).select_related('category', 'user')

        if not recurring_transactions.exists():
            self.stdout.write(self.style.WARNING('⚠️  No recurring transactions found.\n'))
            return

        self.stdout.write(f'📋 Found {recurring_transactions.count()} recurring transactions\n')

        created_count = 0
        skipped_count = 0

        for master in recurring_transactions:
            copy_paid_by = paid_by_for_copy(master, paid_by_override)

            # Start from the most recent copy so we never regenerate old ones
            last_copy = Transaction.objects.filter(
                user=master.user,
                amount=master.amount,
                category=master.category,
                description=master.description,
                is_recurring=False,
            ).order_by('-date').first()

            current_date = last_copy.date if last_copy else master.date

            while True:
                target_date = next_occurrence(
                    current_date,
                    master.recurrence_interval,
                    master.recurrence_days,
                )

                if target_date > today:
                    break

                already_exists = Transaction.objects.filter(
                    user=master.user,
                    amount=master.amount,
                    category=master.category,
                    description=master.description,
                    date=target_date,
                ).exists()

                if already_exists:
                    self.stdout.write(self.style.WARNING(
                        f'⏭️  Skipped: {master.description} - already exists for {target_date}'
                    ))
                    skipped_count += 1
                elif not dry_run:
                    Transaction.objects.create(
                        user=master.user,
                        amount=master.amount,
                        category=master.category,
                        description=master.description,
                        notes=master.notes,
                        date=target_date,
                        is_recurring=False,
                        paid_by=copy_paid_by,
                    )
                    self.stdout.write(self.style.SUCCESS(
                        f'✅ Created: {master.user.username} | {master.description} - '
                        f'€{master.amount} on {target_date}'
                        f'{f" (paid_by={copy_paid_by})" if copy_paid_by else ""}'
                    ))
                    created_count += 1
                else:
                    self.stdout.write(self.style.SUCCESS(
                        f'🔍 [DRY-RUN] Would create: {master.user.username} | {master.description} - '
                        f'€{master.amount} on {target_date}'
                        f'{f" (paid_by={copy_paid_by})" if copy_paid_by else ""}'
                    ))
                    created_count += 1

                current_date = target_date

        self.stdout.write('\n' + '=' * 60)
        if dry_run:
            self.stdout.write(self.style.WARNING('🔍 DRY-RUN MODE - No transactions created'))
        self.stdout.write(self.style.SUCCESS(f'✅ Created transactions: {created_count}'))
        self.stdout.write(self.style.WARNING(f'⏭️  Skipped transactions: {skipped_count}'))
        self.stdout.write('=' * 60 + '\n')
