import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../l10n/app_localizations.dart';
import '../../models/dispute.dart';
import '../../models/json_helpers.dart';
import '../../models/order.dart';
import '../../state/app_state.dart';
import '../../state/customer_state.dart';
import '../../state/dispute_review_state.dart';
import '../../widgets/shimmer_skeletons.dart';
import '../disputes/evidence_picker_section.dart';

class OrderDetailScreen extends StatefulWidget {
  const OrderDetailScreen({
    super.key,
    required this.orderId,
    this.now,
    this.evidencePicker,
  });

  final String orderId;
  final DateTime Function()? now;
  final EvidenceFilePicker? evidencePicker;

  @override
  State<OrderDetailScreen> createState() => _OrderDetailScreenState();
}

class _OrderDetailScreenState extends State<OrderDetailScreen> {
  bool _isLoading = true;
  int _reviewRating = 5;
  final _reviewCommentCtrl = TextEditingController();
  final List<DisputeEvidenceFileInput> _reviewImages = [];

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

  @override
  void dispose() {
    _reviewCommentCtrl.dispose();
    super.dispose();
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

  Future<void> _showComplaintDialog(
    OrderDetail order,
    AppLocalizations l10n,
  ) async {
    String complaintType = kComplaintTypes.first;
    final descCtrl = TextEditingController();
    final attachments = <DisputeEvidenceFileInput>[];

    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setDialogState) => AlertDialog(
          title: Text(l10n.fileComplaintButton),
          content: SingleChildScrollView(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                DropdownButtonFormField<String>(
                  key: const Key('complaint_type_dropdown'),
                  initialValue: complaintType,
                  decoration: InputDecoration(
                    labelText: l10n.complaintTypeLabel,
                  ),
                  items: kComplaintTypes
                      .map((t) => DropdownMenuItem(value: t, child: Text(t)))
                      .toList(),
                  onChanged: (v) {
                    if (v != null) setDialogState(() => complaintType = v);
                  },
                ),
                const SizedBox(height: 8),
                TextField(
                  key: const Key('complaint_description_field'),
                  controller: descCtrl,
                  maxLines: 3,
                  decoration: InputDecoration(
                    labelText: l10n.complaintDescriptionLabel,
                  ),
                ),
                const SizedBox(height: 12),
                EvidencePickerSection(
                  orderId: order.id,
                  picker: widget.evidencePicker,
                  attachments: attachments,
                  onAttached: (file) =>
                      setDialogState(() => attachments.add(file)),
                  onRemoved: (idx) =>
                      setDialogState(() => attachments.removeAt(idx)),
                ),
              ],
            ),
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.of(ctx).pop(false),
              child: Text(l10n.commonCancel),
            ),
            FilledButton(
              key: const Key('complaint_submit_btn'),
              onPressed: () => Navigator.of(ctx).pop(true),
              child: Text(l10n.submitComplaintButton),
            ),
          ],
        ),
      ),
    );

    if (confirmed == true && mounted) {
      final desc = descCtrl.text.trim();
      if (desc.isNotEmpty) {
        final created =
            await context.read<DisputeReviewState>().submitComplaint(
                  order.id,
                  complaintType: complaintType,
                  description: desc,
                  evidenceFiles: List<DisputeEvidenceFileInput>.from(
                    attachments,
                  ),
                );
        if (created != null && mounted) {
          await context.read<CustomerState>().loadOrderDetail(order.id);
        }
      }
    }
  }

  Future<void> _showCodDiscrepancyDialog(
    OrderDetail order,
    AppLocalizations l10n,
  ) async {
    final cashCtrl = TextEditingController(
      text: order.totalCodDuePkr.toStringAsFixed(2),
    );
    final descCtrl = TextEditingController();
    final attachments = <DisputeEvidenceFileInput>[];

    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setDialogState) => AlertDialog(
          title: Text(l10n.reportCodDiscrepancyButton),
          content: SingleChildScrollView(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                TextField(
                  key: const Key('cod_claimed_cash_field'),
                  controller: cashCtrl,
                  keyboardType:
                      const TextInputType.numberWithOptions(decimal: true),
                  decoration: InputDecoration(
                    labelText: l10n.claimedCashLabel,
                  ),
                ),
                const SizedBox(height: 8),
                TextField(
                  key: const Key('cod_description_field'),
                  controller: descCtrl,
                  maxLines: 3,
                  decoration: InputDecoration(
                    labelText: l10n.codDiscrepancyDescriptionLabel,
                  ),
                ),
                const SizedBox(height: 12),
                EvidencePickerSection(
                  orderId: order.id,
                  picker: widget.evidencePicker,
                  attachments: attachments,
                  onAttached: (file) =>
                      setDialogState(() => attachments.add(file)),
                  onRemoved: (idx) =>
                      setDialogState(() => attachments.removeAt(idx)),
                ),
              ],
            ),
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.of(ctx).pop(false),
              child: Text(l10n.commonCancel),
            ),
            FilledButton(
              key: const Key('cod_discrepancy_submit_btn'),
              onPressed: () => Navigator.of(ctx).pop(true),
              child: Text(l10n.submitCodDiscrepancyButton),
            ),
          ],
        ),
      ),
    );

    if (confirmed == true && mounted) {
      final claimed = double.tryParse(cashCtrl.text.trim());
      final desc = descCtrl.text.trim();
      if (claimed != null && desc.isNotEmpty) {
        final created =
            await context.read<DisputeReviewState>().submitCodDiscrepancy(
                  order.id,
                  claimedCashPkr: claimed,
                  description: desc,
                  evidenceFiles: List<DisputeEvidenceFileInput>.from(
                    attachments,
                  ),
                );
        if (created != null && mounted) {
          await context.read<CustomerState>().loadOrderDetail(order.id);
        }
      }
    }
  }

  Future<void> _showCodCustomerNoteDialog(
    OrderDetail order,
    AppLocalizations l10n,
  ) async {
    final noteCtrl = TextEditingController();
    final attachments = <DisputeEvidenceFileInput>[];

    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setDialogState) => AlertDialog(
          title: Text(l10n.addCustomerNoteButton),
          content: SingleChildScrollView(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                TextField(
                  key: const Key('cod_customer_note_field'),
                  controller: noteCtrl,
                  maxLines: 3,
                  decoration: InputDecoration(
                    labelText: l10n.customerNoteLabel,
                  ),
                ),
                const SizedBox(height: 12),
                EvidencePickerSection(
                  orderId: order.id,
                  picker: widget.evidencePicker,
                  attachments: attachments,
                  onAttached: (file) =>
                      setDialogState(() => attachments.add(file)),
                  onRemoved: (idx) =>
                      setDialogState(() => attachments.removeAt(idx)),
                ),
              ],
            ),
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.of(ctx).pop(false),
              child: Text(l10n.commonCancel),
            ),
            FilledButton(
              key: const Key('cod_customer_note_submit_btn'),
              onPressed: () => Navigator.of(ctx).pop(true),
              child: Text(l10n.submitCustomerNoteButton),
            ),
          ],
        ),
      ),
    );

    if (confirmed == true && mounted) {
      final note = noteCtrl.text.trim();
      if (note.isNotEmpty) {
        final updated =
            await context.read<DisputeReviewState>().submitCodCustomerNote(
                  order.id,
                  note: note,
                  evidenceFiles: List<DisputeEvidenceFileInput>.from(
                    attachments,
                  ),
                );
        if (updated != null && mounted) {
          await context.read<CustomerState>().loadOrderDetail(order.id);
        }
      }
    }
  }

  Future<void> _submitReview(OrderDetail order) async {
    final disputeState = context.read<DisputeReviewState>();
    final review = await disputeState.submitReview(
      order.id,
      rating: _reviewRating,
      commentText: _reviewCommentCtrl.text.trim(),
      imagePaths: _reviewImages.map((f) => f.storagePath).toList(),
    );
    if (review != null && mounted) {
      _reviewCommentCtrl.clear();
      setState(() => _reviewImages.clear());
      await context.read<CustomerState>().loadOrderDetail(order.id);
    }
  }

  DisputeReviewState? _maybeWatchDisputeState(BuildContext context) {
    try {
      return context.watch<DisputeReviewState>();
    } on ProviderNotFoundException {
      return null;
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final lang = context.watch<AppState>().locale.languageCode;
    final customerState = context.watch<CustomerState>();
    final disputeState = _maybeWatchDisputeState(context);
    final order = customerState.selectedOrder;
    final nowUtc = (widget.now ?? DateTime.now)().toUtc();
    final inIssueWindow = order != null && order.isWithinIssueWindow(nowUtc);
    final sessionComplaint =
        order != null ? disputeState?.complaintForOrder(order.id) : null;
    final sessionDiscrepancy =
        order != null ? disputeState?.discrepancyForOrder(order.id) : null;
    final sessionReview =
        order != null ? disputeState?.reviewForOrder(order.id) : null;
    final isDisputeBusy = disputeState?.isBusy ?? false;
    final hasSellerFiledCod = order?.codDiscrepancy != null &&
        order!.codDiscrepancy!.reportedByRole == 'seller';

    return Scaffold(
      appBar: AppBar(
        title: Text(order?.orderNumber ?? l10n.ordersTab),
      ),
      body: _isLoading
          ? SkeletonList(
              itemCount: 3,
              itemBuilder: (_, _) => const OrderCardSkeleton(),
            )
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

                    if (disputeState?.errorMessage != null) ...[
                      const SizedBox(height: 12),
                      Card(
                        key: const Key('dispute_error_banner'),
                        color: Theme.of(context).colorScheme.errorContainer,
                        child: ListTile(
                          leading: Icon(
                            Icons.error_outline,
                            color: Theme.of(context)
                                .colorScheme
                                .onErrorContainer,
                          ),
                          title: Text(
                            disputeState!.errorMessage!,
                            style: TextStyle(
                              color: Theme.of(context)
                                  .colorScheme
                                  .onErrorContainer,
                            ),
                          ),
                          trailing: IconButton(
                            icon: const Icon(Icons.close),
                            onPressed: disputeState.clearError,
                          ),
                        ),
                      ),
                    ],

                    // Disputes & 2-hour issue window section
                    if (disputeState != null &&
                        (inIssueWindow ||
                            order.complaintOpen ||
                            order.codDiscrepancy != null ||
                            sessionComplaint != null ||
                            sessionDiscrepancy != null)) ...[
                      const SizedBox(height: 16),
                      Card(
                        key: const Key('customer_disputes_section'),
                        child: Padding(
                          padding: const EdgeInsets.all(12),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text(
                                l10n.disputesSectionTitle,
                                style: Theme.of(context).textTheme.titleMedium,
                              ),
                              const SizedBox(height: 4),
                              Text(
                                inIssueWindow
                                    ? l10n.issueWindowActiveNotice
                                    : l10n.issueWindowExpiredNotice,
                                style: Theme.of(context).textTheme.bodySmall,
                              ),
                              if (order.complaintOpen ||
                                  sessionComplaint != null) ...[
                                const SizedBox(height: 8),
                                Text(
                                  sessionComplaint != null
                                      ? '${l10n.complaintFiledTitle}: ${sessionComplaint.complaintType} (${sessionComplaint.status})'
                                      : l10n.complaintOpenNotice,
                                  key: const Key('customer_complaint_status'),
                                  style: Theme.of(context).textTheme.titleSmall,
                                ),
                                if (sessionComplaint != null) ...[
                                  const SizedBox(height: 4),
                                  Text(sessionComplaint.description),
                                  if (sessionComplaint.sellerResponse != null &&
                                      sessionComplaint
                                          .sellerResponse!.isNotEmpty)
                                    Padding(
                                      padding: const EdgeInsets.only(top: 4),
                                      child: Text(
                                        sessionComplaint.sellerResponse!,
                                      ),
                                    ),
                                  SubmittedEvidenceList(
                                    evidenceFiles:
                                        sessionComplaint.evidenceFiles,
                                    canDelete:
                                        sessionComplaint.status == 'OPEN',
                                  ),
                                ],
                              ],
                              if (sessionDiscrepancy != null ||
                                  order.codDiscrepancy != null) ...[
                                const SizedBox(height: 8),
                                Text(
                                  '${l10n.codDiscrepancyTitle} (${sessionDiscrepancy?.status ?? order.codDiscrepancy!.status})',
                                  key: const Key('customer_cod_status'),
                                  style: Theme.of(context).textTheme.titleSmall,
                                ),
                                Text(
                                  '${formatPkr(sessionDiscrepancy?.claimedCashPkr ?? order.codDiscrepancy!.claimedCashPkr)} / ${formatPkr(sessionDiscrepancy?.expectedCashPkr ?? order.codDiscrepancy!.expectedCashPkr)}',
                                ),
                                Text(
                                  sessionDiscrepancy?.description ??
                                      order.codDiscrepancy!.description,
                                ),
                                if (sessionDiscrepancy != null)
                                  SubmittedEvidenceList(
                                    evidenceFiles:
                                        sessionDiscrepancy.evidenceFiles,
                                    canDelete:
                                        sessionDiscrepancy.status == 'OPEN',
                                  ),
                              ],
                              if (inIssueWindow) ...[
                                const SizedBox(height: 10),
                                Wrap(
                                  spacing: 8,
                                  runSpacing: 8,
                                  children: [
                                    if (!order.complaintOpen &&
                                        sessionComplaint == null)
                                      OutlinedButton(
                                        key: const Key('file_complaint_button'),
                                        onPressed: isDisputeBusy
                                            ? null
                                            : () => _showComplaintDialog(
                                                  order,
                                                  l10n,
                                                ),
                                        child: Text(l10n.fileComplaintButton),
                                      ),
                                    if (hasSellerFiledCod)
                                      OutlinedButton(
                                        key: const Key(
                                          'add_customer_note_button',
                                        ),
                                        onPressed: isDisputeBusy
                                            ? null
                                            : () => _showCodCustomerNoteDialog(
                                                  order,
                                                  l10n,
                                                ),
                                        child: Text(l10n.addCustomerNoteButton),
                                      )
                                    else if (order.codDiscrepancy == null &&
                                        sessionDiscrepancy == null)
                                      OutlinedButton(
                                        key: const Key(
                                          'report_cod_discrepancy_button',
                                        ),
                                        onPressed: isDisputeBusy
                                            ? null
                                            : () => _showCodDiscrepancyDialog(
                                                  order,
                                                  l10n,
                                                ),
                                        child: Text(
                                          l10n.reportCodDiscrepancyButton,
                                        ),
                                      ),
                                  ],
                                ),
                              ],
                            ],
                          ),
                        ),
                      ),
                    ],

                    // Verified Review section
                    if (sessionReview != null) ...[
                      const SizedBox(height: 16),
                      Card(
                        key: const Key('review_submitted_card'),
                        child: ListTile(
                          leading: const Icon(Icons.star, color: Colors.amber),
                          title: Text(l10n.reviewSubmittedNotice),
                          subtitle: Text(
                            '${sessionReview.rating}/5${sessionReview.commentText != null ? ' • ${sessionReview.commentText}' : ''}',
                          ),
                        ),
                      ),
                    ] else if (disputeState != null &&
                        order.canReview &&
                        !order.complaintOpen &&
                        sessionComplaint == null) ...[
                      const SizedBox(height: 16),
                      Card(
                        key: const Key('verified_review_card'),
                        child: Padding(
                          padding: const EdgeInsets.all(12),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text(
                                l10n.verifiedReviewTitle,
                                style: Theme.of(context).textTheme.titleMedium,
                              ),
                              const SizedBox(height: 6),
                              Text(l10n.reviewRatingLabel),
                              Row(
                                children: [
                                  for (var star = 1; star <= 5; star++)
                                    IconButton(
                                      key: Key('review_star_$star'),
                                      icon: Icon(
                                        star <= _reviewRating
                                            ? Icons.star
                                            : Icons.star_border,
                                        color: Colors.amber,
                                      ),
                                      onPressed: () =>
                                          setState(() => _reviewRating = star),
                                    ),
                                ],
                              ),
                              TextField(
                                key: const Key('review_comment_field'),
                                controller: _reviewCommentCtrl,
                                maxLines: 2,
                                decoration: InputDecoration(
                                  labelText: l10n.reviewCommentLabel,
                                ),
                              ),
                              const SizedBox(height: 8),
                              EvidencePickerSection(
                                orderId: order.id,
                                picker: widget.evidencePicker,
                                attachments: _reviewImages,
                                maxFiles: 5,
                                onAttached: (file) =>
                                    setState(() => _reviewImages.add(file)),
                                onRemoved: (idx) =>
                                    setState(() => _reviewImages.removeAt(idx)),
                              ),
                              const SizedBox(height: 10),
                              FilledButton(
                                key: const Key('submit_review_button'),
                                onPressed: isDisputeBusy
                                    ? null
                                    : () => _submitReview(order),
                                child: Text(l10n.submitReviewButton),
                              ),
                            ],
                          ),
                        ),
                      ),
                    ] else if (order.canReview &&
                        (order.complaintOpen || sessionComplaint != null)) ...[
                      const SizedBox(height: 16),
                      Card(
                        key: const Key('review_blocked_notice'),
                        child: ListTile(
                          leading: const Icon(Icons.info_outline),
                          title: Text(l10n.reviewBlockedByComplaintNotice),
                        ),
                      ),
                    ],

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
