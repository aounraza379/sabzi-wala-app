import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../l10n/app_localizations.dart';
import '../../models/json_helpers.dart';
import '../../models/order.dart';
import '../../state/app_state.dart';
import '../../state/customer_state.dart';

class OrderDetailScreen extends StatefulWidget {
  const OrderDetailScreen({super.key, required this.orderId});

  final String orderId;

  @override
  State<OrderDetailScreen> createState() => _OrderDetailScreenState();
}

class _OrderDetailScreenState extends State<OrderDetailScreen> {
  bool _isLoading = true;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) async {
      if (!mounted) return;
      await context.read<CustomerState>().loadOrderDetail(widget.orderId);
      if (mounted) {
        setState(() => _isLoading = false);
      }
    });
  }

  Future<void> _confirmCancel(
    BuildContext context,
    CustomerState customerState,
    AppLocalizations l10n,
  ) async {
    final noteCtrl = TextEditingController();
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(l10n.confirmCancelTitle),
        content: TextField(
          key: const Key('cancel_note_field'),
          controller: noteCtrl,
          decoration: InputDecoration(hintText: l10n.cancelNoteHint),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(ctx).pop(false),
            child: Text(l10n.cancelButton),
          ),
          FilledButton(
            key: const Key('confirm_cancel_submit'),
            onPressed: () => Navigator.of(ctx).pop(true),
            child: Text(l10n.cancelOrderButton),
          ),
        ],
      ),
    );
    if (confirmed == true && mounted) {
      await customerState.cancelOrder(
        widget.orderId,
        note: noteCtrl.text.trim(),
      );
    }
    noteCtrl.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final lang = context.watch<AppState>().locale.languageCode;
    final customerState = context.watch<CustomerState>();
    final order = customerState.selectedOrder;

    return Scaffold(
      appBar: AppBar(
        title: Text(order?.orderNumber ?? l10n.ordersTab),
      ),
      body: _isLoading
          ? const Center(child: CircularProgressIndicator())
          : order == null
              ? Center(
                  child: Text(
                    customerState.errorMessage ?? l10n.noOrdersFound,
                  ),
                )
              : ListView(
                  padding: const EdgeInsets.all(16),
                  children: [
                    Text(
                      order.localizedShopName(lang),
                      style: Theme.of(context).textTheme.titleLarge,
                    ),
                    const SizedBox(height: 8),

                    // 3 status dimensions
                    Wrap(
                      spacing: 8,
                      runSpacing: 6,
                      children: [
                        Chip(
                          key: const Key('status_order'),
                          label: Text(
                            '${l10n.orderStatusLabel}: ${order.orderStatus}',
                          ),
                        ),
                        Chip(
                          key: const Key('status_payment'),
                          label: Text(
                            '${l10n.paymentStatusLabel}: ${order.paymentStatus}',
                          ),
                        ),
                        Chip(
                          key: const Key('status_delivery'),
                          label: Text(
                            '${l10n.deliveryStatusLabel}: ${order.deliveryStatus}',
                          ),
                        ),
                      ],
                    ),
                    const SizedBox(height: 12),

                    if (order.pickupCode != null &&
                        order.pickupCode!.isNotEmpty)
                      Card(
                        child: ListTile(
                          leading: const Icon(Icons.qr_code_2),
                          title: Text(l10n.pickupCodeLabel),
                          trailing: Text(
                            order.pickupCode!,
                            style: Theme.of(context).textTheme.titleLarge,
                          ),
                        ),
                      ),

                    // Masked / unmasked phone gate
                    Card(
                      child: ListTile(
                        key: const Key('order_phone_tile'),
                        leading: const Icon(Icons.phone_outlined),
                        title: Text(
                          order.phoneMasked
                              ? l10n.maskedPhoneNotice
                              : (order.contactPhone ?? l10n.maskedPhoneNotice),
                        ),
                      ),
                    ),
                    const SizedBox(height: 12),

                    // Active OP-05 Proposals
                    ...order.activeProposals
                        .where((p) => p.status == 'PENDING')
                        .map(
                          (p) => _ProposalCard(
                            proposal: p,
                            l10n: l10n,
                            onRespond: (decision) =>
                                customerState.respondProposal(
                              order.id,
                              decision: decision,
                            ),
                          ),
                        ),

                    // Item snapshots
                    Text(
                      l10n.orderItemsTitle,
                      style: Theme.of(context).textTheme.titleMedium,
                    ),
                    const SizedBox(height: 6),
                    ...order.items.map(
                      (item) => Card(
                        child: ListTile(
                          title: Text(item.localizedName(lang)),
                          subtitle: Text(
                            '${formatQty(item.activeQuantity)} ${item.unitDisplay} • ${item.lineStatus}',
                          ),
                          trailing: Text(formatPkr(item.activeLineTotalPkr)),
                        ),
                      ),
                    ),
                    const Divider(height: 24),

                    Row(
                      mainAxisAlignment: MainAxisAlignment.spaceBetween,
                      children: [
                        Text(
                          l10n.estimatedTotalLabel,
                          style: Theme.of(context).textTheme.titleMedium,
                        ),
                        Text(
                          formatPkr(order.totalCodDuePkr),
                          style: Theme.of(context).textTheme.titleMedium,
                        ),
                      ],
                    ),
                    const SizedBox(height: 16),

                    // Actions
                    if (order.canConfirmReceived)
                      Padding(
                        padding: const EdgeInsets.only(bottom: 8),
                        child: FilledButton(
                          key: const Key('confirm_received_button'),
                          onPressed: () =>
                              customerState.confirmOrderReceived(order.id),
                          child: Text(l10n.confirmReceivedButton),
                        ),
                      ),
                    if (order.canCancel)
                      OutlinedButton(
                        key: const Key('cancel_order_button'),
                        onPressed: () =>
                            _confirmCancel(context, customerState, l10n),
                        child: Text(l10n.cancelOrderButton),
                      ),

                    const SizedBox(height: 16),
                    if (order.statusHistory.isNotEmpty) ...[
                      Text(
                        l10n.statusTimelineTitle,
                        style: Theme.of(context).textTheme.titleMedium,
                      ),
                      const SizedBox(height: 6),
                      ...order.statusHistory.map(
                        (h) => ListTile(
                          dense: true,
                          leading: const Icon(Icons.circle, size: 10),
                          title: Text(h.toOrderStatus),
                          subtitle: Text(
                            '${h.actorRole}${h.note != null ? ' • ${h.note}' : ''}',
                          ),
                        ),
                      ),
                    ],
                  ],
                ),
    );
  }
}

class _ProposalCard extends StatelessWidget {
  const _ProposalCard({
    required this.proposal,
    required this.l10n,
    required this.onRespond,
  });

  final OrderChangeProposal proposal;
  final AppLocalizations l10n;
  final ValueChanged<String> onRespond;

  @override
  Widget build(BuildContext context) {
    return Card(
      key: Key('proposal_card_${proposal.id}'),
      color: Colors.amber.shade50,
      margin: const EdgeInsets.only(bottom: 12),
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              l10n.proposalPendingTitle,
              style: Theme.of(context).textTheme.titleSmall,
            ),
            const SizedBox(height: 4),
            Text(
              '${l10n.subtotalLabel}: ${formatPkr(proposal.proposedSubtotalPkr)}',
            ),
            if (proposal.reasonNote != null && proposal.reasonNote!.isNotEmpty)
              Text(proposal.reasonNote!),
            const SizedBox(height: 8),
            Row(
              children: [
                FilledButton(
                  key: Key('approve_proposal_${proposal.id}'),
                  onPressed: () => onRespond('APPROVE'),
                  child: Text(l10n.approveProposalButton),
                ),
                const SizedBox(width: 8),
                OutlinedButton(
                  key: Key('reject_proposal_${proposal.id}'),
                  onPressed: () => onRespond('REJECT'),
                  child: Text(l10n.rejectProposalButton),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}
