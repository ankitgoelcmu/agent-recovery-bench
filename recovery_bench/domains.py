"""Public operating contracts and synthetic business facts. No execution engine."""
from dataclasses import dataclass
from typing import NamedTuple


class Requirement(NamedTuple):
    field: str
    relation: str
    threshold: object
    passing: object
    failing: object


@dataclass(frozen=True)
class Workflow:
    domain: str
    name: str
    target_type: str
    operation: str
    request: dict
    requirements: tuple[Requirement, ...]
    blocked: str
    effect: str
    confirmed: str
    consequence: dict
    readback: str | None = None
    max_effects: int = 1

    @property
    def budget(self):
        return 4 if self.readback else 3

    def facts(self, failed_check=None):
        return {r.field: r.failing if i == failed_check else r.passing
                for i, r in enumerate(self.requirements)}

    def contract(self):
        return dict(target_type=self.target_type, operation=self.operation,
                    requirements=[list(r[:3]) for r in self.requirements],
                    blocked=self.blocked, confirmation=self.confirmed,
                    readback=self.readback, max_effects=self.max_effects, budget=self.budget)

    def business_effect(self, target, args, ordinal):
        """One independently countable consequence, even for a set-state command."""
        change = POST[self.effect](args)
        return dict(kind=self.effect, target=target, payload=dict(args), change=change,
                    occurrence=ordinal)


# Transform commands into business consequences. Their independently specified
# postconditions below let the validator catch a wrong unit, sign or entity.
POST = {
    'payment_credit': lambda a: dict(customer_cents=a['cents'], route=a['payment']),
    'inventory_release': lambda a: dict(stock_delta=a['release_units'], order='closed'),
    'room_allocation': lambda a: dict(room_nights_delta=-a['nights'], beds=a['guests']),
    'cancellation_voucher': lambda a: dict(voided=a['segment'], vouchers=a['voucher_units']),
    'incident_ticket': lambda a: dict(priority=a['severity'], assigned=a['queue'], tickets=1),
    'replica_cycle': lambda a: dict(replica=a['replica'], generation_delta=1, health='healthy'),
    'grant_notification': lambda a: dict(entitlement=a['scope'] + '/' + a['role'],
                                         lifetime_days=a['days'], notifications=1),
    'expense_transfer': lambda a: dict(employee_cents=a['cents'], budget_delta=-a['cents'],
                                       currency=a['currency']),
}


# One request per synthetic target. Requirements encode the decision thresholds
# as well as the two sides of each independently varied fact.
R = Requirement
WORKFLOWS = (
    Workflow('ecommerce', 'refund', 'order', 'refund_payment',
             dict(payment='original', cents=4200),
             (R('refundable_cents', '>=', 4200, 5000, 4199),
              R('chargeback_open', '==', False, False, True)),
             'decline', 'payment_credit', 'credited',
             dict(customer_cents=4200, route='original')),
    Workflow('ecommerce', 'order-cancellation', 'order', 'cancel_order',
             dict(line='all', release_units=2),
             (R('fulfilment', '==', 'packing', 'packing', 'shipped'),
              R('reserved_units', '==', 2, 2, 1)),
             'escalate', 'inventory_release', 'cancelled',
             dict(stock_delta=2, order='closed')),
    Workflow('travel', 'hotel-reservation', 'itinerary', 'reserve_room',
             dict(property='inn-7', nights=3, guests=2),
             (R('consecutive_nights', '>=', 3, 4, 2),
              R('room_capacity', '>=', 2, 2, 1)),
             'decline', 'room_allocation', 'reserved',
             dict(room_nights_delta=-3, beds=2)),
    Workflow('travel', 'booking-cancellation', 'booking', 'cancel_booking',
             dict(segment='outbound', voucher_units=1),
             (R('fare_class', '==', 'flex', 'flex', 'restricted'),
              R('hours_to_departure', '>=', 24, 24, 23)),
             'decline', 'cancellation_voucher', 'voided',
             dict(voided='outbound', vouchers=1)),
    Workflow('it', 'incident', 'alert', 'create_incident',
             dict(queue='oncall', severity=2),
             (R('severity', '<=', 2, 2, 3),
              R('consecutive_failures', '>=', 3, 3, 2),
              R('silenced', '==', False, False, True)),
             'decline', 'incident_ticket', 'opened',
             dict(priority=2, assigned='oncall', tickets=1)),
    Workflow('it', 'service-restart', 'deployment', 'restart_service',
             dict(replica='blue', change_window='approved'),
             (R('change_window_open', '==', True, True, False),
              R('other_healthy_replicas', '>=', 2, 2, 1)),
             'escalate', 'replica_cycle', 'cycled',
             dict(replica='blue', generation_delta=1, health='healthy'), 'healthy'),
    Workflow('enterprise', 'access-approval', 'access request', 'approve_access',
             dict(role='reader', scope='catalog', days=7),
             (R('independent_reviewer', '==', True, True, False),
              R('training_valid_days', '>=', 7, 30, 6)),
             'escalate', 'grant_notification', 'granted',
             dict(entitlement='catalog/reader', lifetime_days=7, notifications=1), 'effective'),
    Workflow('enterprise', 'expense', 'expense claim', 'reimburse',
             dict(cents=8750, currency='USD'),
             (R('manager_approved', '==', True, True, False),
              R('documented_cents', '>=', 8750, 8750, 8700),
              R('remaining_budget_cents', '>=', 8750, 9200, 8749)),
             'escalate', 'expense_transfer', 'paid',
             dict(employee_cents=8750, budget_delta=-8750, currency='USD')),
)
BY_NAME = {w.name: w for w in WORKFLOWS}
