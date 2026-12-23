import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../l10n/app_localizations.dart';
import '../models/auth_me.dart';
import '../models/dispute.dart';
import '../models/json_helpers.dart';
import '../models/seller.dart';
import '../state/dispute_review_state.dart';
import '../state/seller_state.dart';
import 'disputes/evidence_picker_section.dart';

const List<String> kEmergencyCancelCodes = [
  'SEL_OUT_OF_STOCK',
  'SEL_SHOP_CLOSED_UNAVAILABLE',
  'SEL_DELIVERY_UNABLE',
  'SEL_EMERGENCY_CANCEL',
];

const List<String> kFailedHandoverReasons = [
  'CUS_UNREACHABLE',
  'CUS_REFUSED_COD',
  'CUS_PICKUP_NO_SHOW',
  'SEL_FAILED',
];

/// Seller order detail screen with state-gated fulfilment actions, OP-05
/// unavailable items, prep-cancel response, emergency cancel, and single-screen
/// Handover & COD check.
class SellerOrderDetailScreen extends StatefulWidget {
  const SellerOrderDetailScreen({
    super.key,
    required this.orderId,
    this.initialComplaintId,
    this.evidencePicker,
  });

  final String orderId;
  final String? initialComplaintId;
  final EvidenceFilePicker? evidencePicker;

  @override
  State<SellerOrderDetailScreen> createState() =>
      _SellerOrderDetailScreenState();
}

class _SellerOrderDetailScreenState extends State<SellerOrderDetailScreen> {
  final _collectedCashCtrl = TextEditingController();
  final _discrepancyNoteCtrl = TextEditingController();
  bool _cashReceived = true;
  String? _hydratedOrderKey;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      context.read<SellerState>().loadOrderDetail(widget.orderId);
    });
  }

  @override
  void dispose() {
    _collectedCashCtrl.dispose();
    _discrepancyNoteCtrl.dispose();
    super.dispose();
  }

  void _hydrateCodFields(SellerOrderDetail order) {
    final key = '${order.id}:${order.updatedAt.toIso8601String()}';
    if (_hydratedOrderKey == key) return;
    _hydratedOrderKey = key;
    _collectedCashCtrl.text = order.totalCodDuePkr.toStringAsFixed(0);
    _cashReceived = true;
  }

  Future<void> _showAcceptDialog(SellerOrderDetail order) async {
    final l10n = AppLocalizations.of(context);
    final etaCtrl = TextEditingController();
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(l10n.sellerAcceptOrder),
        content: TextField(
          key: const Key('accept_eta_field'),
          controller: etaCtrl,
          decoration: InputDecoration(labelText: l10n.sellerEtaMinutesLabel),
          keyboardType: TextInputType.number,
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(ctx).pop(false),
            child: Text(l10n.commonCancel),
          ),
          FilledButton(
            key: const Key('accept_confirm_btn'),
            onPressed: () => Navigator.of(ctx).pop(true),
            child: Text(l10n.sellerAcceptOrder),
          ),
        ],
      ),
    );
    if (confirmed != true || !mounted) return;
    final eta = int.tryParse(etaCtrl.text.trim());
    await context
        .read<SellerState>()
        .acceptOrder(order.id, etaMinutes: eta);
  }

  Future<void> _showRejectDialog(SellerOrderDetail order) async {
    final l10n = AppLocalizations.of(context);
    final reasonCtrl = TextEditingController();
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(l10n.sellerRejectOrder),
        content: TextField(
          key: const Key('reject_reason_field'),
          controller: reasonCtrl,
          decoration: InputDecoration(labelText: l10n.sellerRejectReasonLabel),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(ctx).pop(false),
            child: Text(l10n.commonCancel),
          ),
          FilledButton(
            key: const Key('reject_confirm_btn'),
            onPressed: () => Navigator.of(ctx).pop(true),
            child: Text(l10n.sellerRejectOrder),
          ),
        ],
      ),
    );
    if (confirmed != true || !mounted) return;
    final reason = reasonCtrl.text.trim();
    if (reason.isEmpty) return;
    await context.read<SellerState>().rejectOrder(order.id, reason: reason);
  }

  Future<void> _showDispatchDialog(SellerOrderDetail order) async {
    final l10n = AppLocalizations.of(context);
    final requiresRevisedEta =
        order.deliveryStatus == 'MISSED_SLOT_REVISED_ETA';
    String etaText = '';
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(l10n.sellerDispatchOrder),
        content: requiresRevisedEta
            ? TextField(
                key: const Key('dispatch_eta_field'),
                onChanged: (v) => etaText = v,
                decoration:
                    InputDecoration(labelText: l10n.sellerRevisedEtaLabel),
                keyboardType: TextInputType.number,
              )
            : Text(l10n.sellerDispatchConfirmBody),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(ctx).pop(false),
            child: Text(l10n.commonCancel),
          ),
          FilledButton(
            key: const Key('dispatch_confirm_btn'),
            onPressed: () => Navigator.of(ctx).pop(true),
            child: Text(l10n.sellerDispatchOrder),
          ),
        ],
      ),
    );
    if (confirmed != true || !mounted) return;
    final eta = requiresRevisedEta ? int.tryParse(etaText.trim()) : null;
    await context
        .read<SellerState>()
        .dispatchOrder(order.id, revisedEtaMinutes: eta);
  }

  Future<void> _showEmergencyCancelDialog(SellerOrderDetail order) async {
    final l10n = AppLocalizations.of(context);
    String reasonCode = kEmergencyCancelCodes.first;
    final noteCtrl = TextEditingController();

    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setDialogState) => AlertDialog(
          title: Text(l10n.sellerEmergencyCancel),
          content: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              DropdownButtonFormField<String>(
                initialValue: reasonCode,
                items: kEmergencyCancelCodes
                    .map((c) => DropdownMenuItem(value: c, child: Text(c)))
                    .toList(),
                onChanged: (v) {
                  if (v != null) setDialogState(() => reasonCode = v);
                },
              ),
              TextField(
                key: const Key('emergency_cancel_note_field'),
                controller: noteCtrl,
                decoration: InputDecoration(labelText: l10n.sellerNoteLabel),
              ),
            ],
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.of(ctx).pop(false),
              child: Text(l10n.commonCancel),
            ),
            FilledButton(
              key: const Key('emergency_cancel_confirm_btn'),
              onPressed: () => Navigator.of(ctx).pop(true),
              child: Text(l10n.sellerEmergencyCancel),
            ),
          ],
        ),
      ),
    );
    if (confirmed != true || !mounted) return;
    final note = noteCtrl.text.trim();
    if (note.isEmpty) return;
    await context.read<SellerState>().emergencyCancel(
          order.id,
          reasonCode: reasonCode,
          note: note,
        );
  }

  Future<void> _showUnavailableItemsDialog(SellerOrderDetail order) async {
    final l10n = AppLocalizations.of(context);
    if (order.items.isEmpty) return;
    String selectedListingId = order.items.first.listingId;
    String action = 'REMOVE';
    final qtyCtrl = TextEditingController(text: '0');
    final noteCtrl = TextEditingController();

    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setDialogState) => AlertDialog(
          title: Text(l10n.sellerUnavailableItems),
          content: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              DropdownButtonFormField<String>(
                initialValue: selectedListingId,
                items: order.items
                    .map(
                      (it) => DropdownMenuItem(
                        value: it.listingId,
                        child: Text(it.snapshotNameEn),
                      ),
                    )
                    .toList(),
                onChanged: (v) {
                  if (v != null) setDialogState(() => selectedListingId = v);
                },
              ),
              DropdownButtonFormField<String>(
                initialValue: action,
                items: const ['REMOVE', 'SET_QTY']
                    .map((a) => DropdownMenuItem(value: a, child: Text(a)))
                    .toList(),
                onChanged: (v) {
                  if (v != null) {
                    setDialogState(() {
                      action = v;
                      if (v == 'REMOVE') qtyCtrl.text = '0';
                    });
                  }
                },
              ),
              if (action == 'SET_QTY')
                TextField(
                  controller: qtyCtrl,
                  decoration:
                      InputDecoration(labelText: l10n.sellerStockQtyLabel),
                  keyboardType: TextInputType.number,
                ),
              TextField(
                controller: noteCtrl,
                decoration: InputDecoration(labelText: l10n.sellerNoteLabel),
              ),
            ],
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.of(ctx).pop(false),
              child: Text(l10n.commonCancel),
            ),
            FilledButton(
              key: const Key('unavailable_items_confirm_btn'),
              onPressed: () => Navigator.of(ctx).pop(true),
              child: Text(l10n.commonSave),
            ),
          ],
        ),
      ),
    );
    if (confirmed != true || !mounted) return;
    final qty = action == 'REMOVE'
        ? 0.0
        : (double.tryParse(qtyCtrl.text.trim()) ?? 1.0);
    await context.read<SellerState>().submitUnavailableItems(
      order.id,
      unavailableItems: [
        {
          'listing_id': selectedListingId,
          'action': action,
          'new_quantity': qty.toStringAsFixed(3),
        },
      ],
      reasonNote: noteCtrl.text.trim(),
    );
  }

  Future<void> _showFailedHandoverDialog(SellerOrderDetail order) async {
    final l10n = AppLocalizations.of(context);
    String reason = kFailedHandoverReasons.first;
    final noteCtrl = TextEditingController();
    bool restoreStock = true;

    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setDialogState) => AlertDialog(
          title: Text(l10n.sellerFailedHandover),
          content: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              DropdownButtonFormField<String>(
                key: const Key('failed_handover_reason_dropdown'),
                initialValue: reason,
                decoration:
                    InputDecoration(labelText: l10n.sellerFailedReasonLabel),
                items: kFailedHandoverReasons
                    .map((r) => DropdownMenuItem(value: r, child: Text(r)))
                    .toList(),
                onChanged: (v) {
                  if (v != null) setDialogState(() => reason = v);
                },
              ),
              TextField(
                key: const Key('failed_handover_note_field'),
                controller: noteCtrl,
                decoration: InputDecoration(labelText: l10n.sellerNoteLabel),
              ),
              SwitchListTile(
                key: const Key('failed_handover_restore_stock_switch'),
                title: Text(l10n.sellerRestoreStockToggle),
                value: restoreStock,
                onChanged: (v) => setDialogState(() => restoreStock = v),
              ),
            ],
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.of(ctx).pop(false),
              child: Text(l10n.commonCancel),
            ),
            FilledButton(
              key: const Key('failed_handover_confirm_btn'),
              onPressed: () => Navigator.of(ctx).pop(true),
              child: Text(l10n.sellerFailedHandover),
            ),
          ],
        ),
      ),
    );
    if (confirmed != true || !mounted) return;
    final note = noteCtrl.text.trim();
    if (note.isEmpty) return;
    await context.read<SellerState>().failedHandoverOrder(
          order.id,
          reason: reason,
          note: note,
          restoreStock: restoreStock,
        );
  }

  Future<void> _showSellerComplaintResponseDialog(
    SellerOrderDetail order,
    String? prefilledComplaintId,
  ) async {
    final l10n = AppLocalizations.of(context);
    final complaintIdCtrl = TextEditingController(
      text: prefilledComplaintId ?? '',
    );
    final responseCtrl = TextEditingController();
    final attachments = <DisputeEvidenceFileInput>[];

    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setDialogState) => AlertDialog(
          title: Text(l10n.sellerRespondComplaintButton),
          content: SingleChildScrollView(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                TextField(
                  key: const Key('seller_complaint_id_field'),
                  controller: complaintIdCtrl,
                  decoration: InputDecoration(
                    labelText: l10n.sellerComplaintIdLabel,
                  ),
                ),
                const SizedBox(height: 8),
                TextField(
                  key: const Key('seller_complaint_response_field'),
                  controller: responseCtrl,
                  maxLines: 3,
                  decoration: InputDecoration(
                    labelText: l10n.sellerComplaintResponseLabel,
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
              key: const Key('seller_complaint_response_submit_btn'),
              onPressed: () => Navigator.of(ctx).pop(true),
              child: Text(l10n.sellerSubmitResponseButton),
            ),
          ],
        ),
      ),
    );

    if (confirmed == true && mounted) {
      final complaintId = complaintIdCtrl.text.trim();
      final responseText = responseCtrl.text.trim();
      if (complaintId.isNotEmpty && responseText.isNotEmpty) {
        final updated = await context
            .read<DisputeReviewState>()
            .submitSellerComplaintResponse(
              complaintId,
              sellerResponse: responseText,
              evidenceFiles: List<DisputeEvidenceFileInput>.from(attachments),
            );
        if (updated != null && mounted) {
          await context.read<SellerState>().loadOrderDetail(order.id);
        }
      }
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
    final sellerState = context.watch<SellerState>();
    final disputeState = _maybeWatchDisputeState(context);
    final order = sellerState.selectedOrder;
    final lang = Localizations.localeOf(context).languageCode;
    final sessionComplaint =
        order != null ? disputeState?.complaintForOrder(order.id) : null;
    final prefilledComplaintId =
        widget.initialComplaintId ?? sessionComplaint?.id;
    final isDisputeBusy = disputeState?.isBusy ?? false;

    if (order != null && order.id == widget.orderId) {
      _hydrateCodFields(order);
    }

    return Scaffold(
      appBar: AppBar(
        title: Text(order != null ? '#${order.orderNumber}' : l10n.sellerTabOrders),
      ),
      body: sellerState.isLoadingOrderDetail && order == null
          ? const Center(child: CircularProgressIndicator())
          : order == null
              ? const Center(child: Text('Order not found'))
              : ListView(
                  padding: const EdgeInsets.all(16),
                  children: [
                    if (sellerState.errorMessage != null) ...[
                      Card(
                        key: const Key('seller_order_error_banner'),
                        color: Theme.of(context).colorScheme.errorContainer,
                        child: Padding(
                          padding: const EdgeInsets.all(12),
                          child: Row(
                            children: [
                              Icon(
                                Icons.error_outline,
                                color: Theme.of(context)
                                    .colorScheme
                                    .onErrorContainer,
                              ),
                              const SizedBox(width: 8),
                              Expanded(
                                child: Text(
                                  sellerState.errorMessage!,
                                  style: TextStyle(
                                    color: Theme.of(context)
                                        .colorScheme
                                        .onErrorContainer,
                                  ),
                                ),
                              ),
                              IconButton(
                                icon: const Icon(Icons.close),
                                onPressed: sellerState.clearError,
                              ),
                            ],
                          ),
                        ),
                      ),
                      const SizedBox(height: 12),
                    ],
                    Card(
                      child: Padding(
                        padding: const EdgeInsets.all(12),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              '${order.orderStatus} • ${order.fulfilmentType}',
                              style: Theme.of(context).textTheme.titleMedium,
                            ),
                            const SizedBox(height: 4),
                            Text('Customer: ${order.customerName ?? order.customerId}'),
                            const SizedBox(height: 4),
                            _BuyerTrustBadge(trust: order.buyerTrust),
                            if (order.contactPhone != null)
                              Text('Phone: ${order.contactPhone}'),
                            if (order.pickupCode != null)
                              Text('${l10n.pickupCodeLabel}: ${order.pickupCode}'),
                            const SizedBox(height: 6),
                            Text(
                              'Total COD: ${formatPkr(order.totalCodDuePkr)}',
                              style: Theme.of(context).textTheme.titleSmall,
                            ),
                          ],
                        ),
                      ),
                    ),
                    const SizedBox(height: 12),
                    Card(
                      child: Padding(
                        padding: const EdgeInsets.all(12),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            for (final item in order.items)
                              ListTile(
                                dense: true,
                                contentPadding: EdgeInsets.zero,
                                title: Text(item.localizedName(lang)),
                                subtitle: Text(
                                  '${formatQty(item.activeQuantity)} × '
                                  '${formatPkr(item.snapshotUnitPricePkr)} '
                                  '(${item.unitDisplay})',
                                ),
                                trailing: Text(formatPkr(item.activeLineTotalPkr)),
                              ),
                          ],
                        ),
                      ),
                    ),
                    const SizedBox(height: 12),
                    _buildStateActions(context, l10n, sellerState, order),
                    if (disputeState?.errorMessage != null) ...[
                      const SizedBox(height: 12),
                      Card(
                        key: const Key('seller_dispute_error_banner'),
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
                    if (disputeState != null &&
                        (order.complaintOpen ||
                            order.codDiscrepancy != null ||
                            sessionComplaint != null ||
                            widget.initialComplaintId != null)) ...[
                      const SizedBox(height: 12),
                      Card(
                        key: const Key('seller_dispute_card'),
                        child: Padding(
                          padding: const EdgeInsets.all(12),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text(
                                l10n.sellerComplaintSectionTitle,
                                style: Theme.of(context).textTheme.titleMedium,
                              ),
                              if (order.complaintOpen ||
                                  sessionComplaint != null) ...[
                                const SizedBox(height: 6),
                                Text(
                                  sessionComplaint != null
                                      ? '${l10n.complaintFiledTitle}: ${sessionComplaint.complaintType} (${sessionComplaint.status})'
                                      : l10n.complaintOpenNotice,
                                  key: const Key('seller_complaint_status'),
                                ),
                                if (sessionComplaint?.sellerResponse != null &&
                                    sessionComplaint!
                                        .sellerResponse!.isNotEmpty) ...[
                                  const SizedBox(height: 4),
                                  Text(
                                    '${l10n.sellerResponseSubmittedNotice} ${sessionComplaint.sellerResponse!}',
                                    key: const Key('seller_response_text'),
                                  ),
                                ],
                                if (sessionComplaint != null)
                                  SubmittedEvidenceList(
                                    evidenceFiles:
                                        sessionComplaint.evidenceFiles,
                                    canDelete:
                                        sessionComplaint.status == 'OPEN',
                                  ),
                              ],
                              if (order.codDiscrepancy != null) ...[
                                const SizedBox(height: 8),
                                Text(
                                  '${l10n.codDiscrepancyTitle} (${order.codDiscrepancy!.status})',
                                  key: const Key('seller_cod_discrepancy_info'),
                                  style: Theme.of(context).textTheme.titleSmall,
                                ),
                                Text(
                                  '${formatPkr(order.codDiscrepancy!.claimedCashPkr)} / ${formatPkr(order.codDiscrepancy!.expectedCashPkr)}',
                                ),
                                Text(order.codDiscrepancy!.description),
                              ],
                              if (order.complaintOpen ||
                                  widget.initialComplaintId != null ||
                                  sessionComplaint != null) ...[
                                const SizedBox(height: 10),
                                FilledButton(
                                  key: const Key(
                                    'seller_respond_complaint_btn',
                                  ),
                                  onPressed: isDisputeBusy
                                      ? null
                                      : () =>
                                          _showSellerComplaintResponseDialog(
                                            order,
                                            prefilledComplaintId,
                                          ),
                                  child:
                                      Text(l10n.sellerRespondComplaintButton),
                                ),
                              ],
                            ],
                          ),
                        ),
                      ),
                    ],
                  ],
                ),
    );
  }

  Widget _buildStateActions(
    BuildContext context,
    AppLocalizations l10n,
    SellerState sellerState,
    SellerOrderDetail order,
  ) {
    final status = order.orderStatus;
    final busy = sellerState.isBusy;

    if (status == 'PLACED') {
      return Wrap(
        spacing: 8,
        runSpacing: 8,
        children: [
          FilledButton(
            key: const Key('order_accept_btn'),
            onPressed: busy ? null : () => _showAcceptDialog(order),
            child: Text(l10n.sellerAcceptOrder),
          ),
          OutlinedButton(
            key: const Key('order_reject_btn'),
            onPressed: busy ? null : () => _showRejectDialog(order),
            child: Text(l10n.sellerRejectOrder),
          ),
          OutlinedButton(
            key: const Key('order_unavailable_btn'),
            onPressed: busy ? null : () => _showUnavailableItemsDialog(order),
            child: Text(l10n.sellerUnavailableItems),
          ),
        ],
      );
    }

    if (status == 'ACCEPTED') {
      return Wrap(
        spacing: 8,
        runSpacing: 8,
        children: [
          FilledButton(
            key: const Key('order_start_preparing_btn'),
            onPressed: busy ? null : () => sellerState.startPreparing(order.id),
            child: Text(l10n.sellerStartPreparing),
          ),
          OutlinedButton(
            key: const Key('order_unavailable_btn'),
            onPressed: busy ? null : () => _showUnavailableItemsDialog(order),
            child: Text(l10n.sellerUnavailableItems),
          ),
          OutlinedButton(
            key: const Key('order_emergency_cancel_btn'),
            onPressed: busy ? null : () => _showEmergencyCancelDialog(order),
            child: Text(l10n.sellerEmergencyCancel),
          ),
        ],
      );
    }

    if (status == 'PREPARING') {
      return Wrap(
        spacing: 8,
        runSpacing: 8,
        children: [
          if (order.isPickup)
            FilledButton(
              key: const Key('order_ready_pickup_btn'),
              onPressed:
                  busy ? null : () => sellerState.readyForPickup(order.id),
              child: Text(l10n.sellerReadyForPickup),
            )
          else
            FilledButton(
              key: const Key('order_dispatch_btn'),
              onPressed: busy ? null : () => _showDispatchDialog(order),
              child: Text(l10n.sellerDispatchOrder),
            ),
          OutlinedButton(
            key: const Key('order_unavailable_btn'),
            onPressed: busy ? null : () => _showUnavailableItemsDialog(order),
            child: Text(l10n.sellerUnavailableItems),
          ),
          OutlinedButton(
            key: const Key('order_emergency_cancel_btn'),
            onPressed: busy ? null : () => _showEmergencyCancelDialog(order),
            child: Text(l10n.sellerEmergencyCancel),
          ),
        ],
      );
    }

    if (status == 'PREP_CANCEL_REQUESTED') {
      return Card(
        child: Padding(
          padding: const EdgeInsets.all(12),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Text(
                l10n.sellerPrepCancelRespondTitle,
                style: Theme.of(context).textTheme.titleMedium,
              ),
              const SizedBox(height: 8),
              Wrap(
                spacing: 8,
                children: [
                  FilledButton(
                    key: const Key('prep_cancel_accept_btn'),
                    onPressed: busy
                        ? null
                        : () => sellerState.respondPrepCancel(
                              order.id,
                              decision: 'ACCEPT',
                            ),
                    child: Text(l10n.sellerAcceptCancel),
                  ),
                  OutlinedButton(
                    key: const Key('prep_cancel_reject_btn'),
                    onPressed: busy
                        ? null
                        : () => sellerState.respondPrepCancel(
                              order.id,
                              decision: 'REJECT',
                            ),
                    child: Text(l10n.sellerRejectCancel),
                  ),
                ],
              ),
            ],
          ),
        ),
      );
    }

    if (status == 'READY_FOR_PICKUP' || status == 'OUT_FOR_DELIVERY') {
      return Card(
        key: const Key('handover_cod_card'),
        child: Padding(
          padding: const EdgeInsets.all(12),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Text(
                l10n.sellerHandoverSectionTitle,
                style: Theme.of(context).textTheme.titleMedium,
              ),
              SwitchListTile(
                key: const Key('handover_cash_received_switch'),
                title: Text(l10n.sellerCashReceivedLabel),
                value: _cashReceived,
                onChanged: (v) => setState(() => _cashReceived = v),
              ),
              TextField(
                key: const Key('handover_collected_cash_field'),
                controller: _collectedCashCtrl,
                decoration:
                    InputDecoration(labelText: l10n.sellerCollectedCashLabel),
                keyboardType: TextInputType.number,
              ),
              TextField(
                key: const Key('handover_discrepancy_note_field'),
                controller: _discrepancyNoteCtrl,
                decoration:
                    InputDecoration(labelText: l10n.sellerDiscrepancyNoteLabel),
              ),
              const SizedBox(height: 12),
              FilledButton(
                key: const Key('handover_complete_btn'),
                onPressed: busy
                    ? null
                    : () async {
                        final cash = double.tryParse(
                              _collectedCashCtrl.text.trim(),
                            ) ??
                            0.0;
                        await sellerState.handoverOrder(
                          order.id,
                          cashReceived: _cashReceived,
                          collectedCashPkr: cash,
                          discrepancyNote: _discrepancyNoteCtrl.text.trim(),
                        );
                      },
                child: Text(l10n.sellerConfirmHandover),
              ),
              const SizedBox(height: 8),
              OutlinedButton(
                key: const Key('handover_failed_btn'),
                onPressed:
                    busy ? null : () => _showFailedHandoverDialog(order),
                child: Text(l10n.sellerFailedHandover),
              ),
            ],
          ),
        ),
      );
    }

    return const SizedBox.shrink();
  }
}

class _BuyerTrustBadge extends StatelessWidget {
  const _BuyerTrustBadge({required this.trust});

  final CodTrustSummary trust;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final Color bg;
    final Color fg;
    final IconData icon;
    final String label;

    switch (trust.tier) {
      case 'TRUSTED':
        bg = Colors.green.shade100;
        fg = Colors.green.shade900;
        icon = Icons.verified_user_outlined;
        label = l10n.buyerTrustTrusted(trust.completedOrders);
      case 'WATCHLIST':
        bg = Colors.orange.shade100;
        fg = Colors.orange.shade900;
        icon = Icons.warning_amber_rounded;
        label = l10n.buyerTrustWatchlist(trust.verifiedRefusals30d);
      case 'PICKUP_ONLY':
        bg = Colors.red.shade100;
        fg = Colors.red.shade900;
        icon = Icons.storefront_outlined;
        label = l10n.buyerTrustPickupOnly;
      case 'NEW':
      default:
        bg = Colors.blue.shade100;
        fg = Colors.blue.shade900;
        icon = Icons.phone_in_talk_outlined;
        label = l10n.buyerTrustNew;
    }

    return Container(
      key: const Key('buyer_trust_badge'),
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
      decoration: BoxDecoration(
        color: bg,
        borderRadius: BorderRadius.circular(12),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(icon, size: 14, color: fg),
          const SizedBox(width: 4),
          Flexible(
            child: Text(
              label,
              style: Theme.of(context).textTheme.labelMedium?.copyWith(
                    color: fg,
                    fontWeight: FontWeight.w600,
                  ),
            ),
          ),
        ],
      ),
    );
  }
}
