import 'dispute.dart';
import 'json_helpers.dart';

export 'dispute.dart' show CodDiscrepancySummary;

class OrderItemSnapshot {
  const OrderItemSnapshot({
    required this.id,
    required this.listingId,
    this.globalProductId,
    required this.snapshotNameEn,
    required this.snapshotNameUr,
    required this.snapshotUnitType,
    this.snapshotCustomUnit,
    required this.snapshotUnitPricePkr,
    required this.originalQuantity,
    required this.originalLineTotalPkr,
    this.addedViaProposalId,
    required this.activeQuantity,
    required this.activeLineTotalPkr,
    required this.lineStatus,
  });

  final String id;
  final String listingId;
  final String? globalProductId;
  final String snapshotNameEn;
  final String snapshotNameUr;
  final String snapshotUnitType;
  final String? snapshotCustomUnit;
  final double snapshotUnitPricePkr;
  final double originalQuantity;
  final double originalLineTotalPkr;
  final String? addedViaProposalId;
  final double activeQuantity;
  final double activeLineTotalPkr;
  final String lineStatus;

  String localizedName(String languageCode) =>
      languageCode == 'ur' && snapshotNameUr.isNotEmpty
          ? snapshotNameUr
          : snapshotNameEn;

  String get unitDisplay =>
      snapshotCustomUnit != null && snapshotCustomUnit!.isNotEmpty
          ? snapshotCustomUnit!
          : snapshotUnitType;

  factory OrderItemSnapshot.fromJson(Map<String, dynamic> json) {
    return OrderItemSnapshot(
      id: (json['id'] as String?) ?? '',
      listingId: (json['listing_id'] as String?) ?? '',
      globalProductId: json['global_product_id'] as String?,
      snapshotNameEn: (json['snapshot_name_en'] as String?) ?? '',
      snapshotNameUr: (json['snapshot_name_ur'] as String?) ?? '',
      snapshotUnitType: (json['snapshot_unit_type'] as String?) ?? '',
      snapshotCustomUnit: json['snapshot_custom_unit'] as String?,
      snapshotUnitPricePkr: parseDouble(json['snapshot_unit_price_pkr']),
      originalQuantity: parseDouble(json['original_quantity']),
      originalLineTotalPkr: parseDouble(json['original_line_total_pkr']),
      addedViaProposalId: json['added_via_proposal_id'] as String?,
      activeQuantity: parseDouble(json['active_quantity']),
      activeLineTotalPkr: parseDouble(json['active_line_total_pkr']),
      lineStatus: (json['line_status'] as String?) ?? 'ACTIVE',
    );
  }
}

class OrderStatusHistoryEntry {
  const OrderStatusHistoryEntry({
    required this.id,
    this.fromOrderStatus,
    required this.toOrderStatus,
    this.fromPaymentStatus,
    required this.toPaymentStatus,
    this.fromDeliveryStatus,
    required this.toDeliveryStatus,
    this.actorUserId,
    required this.actorRole,
    this.reasonCode,
    this.note,
    required this.createdAt,
  });

  final String id;
  final String? fromOrderStatus;
  final String toOrderStatus;
  final String? fromPaymentStatus;
  final String toPaymentStatus;
  final String? fromDeliveryStatus;
  final String toDeliveryStatus;
  final String? actorUserId;
  final String actorRole;
  final String? reasonCode;
  final String? note;
  final DateTime createdAt;

  factory OrderStatusHistoryEntry.fromJson(Map<String, dynamic> json) {
    return OrderStatusHistoryEntry(
      id: (json['id'] as String?) ?? '',
      fromOrderStatus: json['from_order_status'] as String?,
      toOrderStatus: (json['to_order_status'] as String?) ?? '',
      fromPaymentStatus: json['from_payment_status'] as String?,
      toPaymentStatus: (json['to_payment_status'] as String?) ?? '',
      fromDeliveryStatus: json['from_delivery_status'] as String?,
      toDeliveryStatus: (json['to_delivery_status'] as String?) ?? '',
      actorUserId: json['actor_user_id'] as String?,
      actorRole: (json['actor_role'] as String?) ?? '',
      reasonCode: json['reason_code'] as String?,
      note: json['note'] as String?,
      createdAt: parseDateTime(json['created_at']),
    );
  }
}

class OrderProposalItem {
  const OrderProposalItem({
    required this.id,
    required this.action,
    this.sourceListingId,
    this.targetListingId,
    required this.oldQuantity,
    required this.newQuantity,
    this.targetUnitPricePkr,
  });

  final String id;
  final String action;
  final String? sourceListingId;
  final String? targetListingId;
  final double oldQuantity;
  final double newQuantity;
  final double? targetUnitPricePkr;

  factory OrderProposalItem.fromJson(Map<String, dynamic> json) {
    return OrderProposalItem(
      id: (json['id'] as String?) ?? '',
      action: (json['action'] as String?) ?? '',
      sourceListingId: json['source_listing_id'] as String?,
      targetListingId: json['target_listing_id'] as String?,
      oldQuantity: parseDouble(json['old_quantity']),
      newQuantity: parseDouble(json['new_quantity']),
      targetUnitPricePkr: parseDoubleOrNull(json['target_unit_price_pkr']),
    );
  }
}

class OrderChangeProposal {
  const OrderChangeProposal({
    required this.id,
    required this.proposalType,
    required this.originState,
    required this.initiatedBy,
    required this.status,
    required this.proposedSubtotalPkr,
    this.promisedEtaAt,
    this.reasonNote,
    required this.expiresAt,
    this.respondedAt,
    required this.createdAt,
    this.items = const [],
  });

  final String id;
  final String proposalType;
  final String originState;
  final String initiatedBy;
  final String status;
  final double proposedSubtotalPkr;
  final DateTime? promisedEtaAt;
  final String? reasonNote;
  final DateTime expiresAt;
  final DateTime? respondedAt;
  final DateTime createdAt;
  final List<OrderProposalItem> items;

  factory OrderChangeProposal.fromJson(Map<String, dynamic> json) {
    final itemsRaw = (json['items'] as List<dynamic>?) ?? const [];
    return OrderChangeProposal(
      id: (json['id'] as String?) ?? '',
      proposalType: (json['proposal_type'] as String?) ?? '',
      originState: (json['origin_state'] as String?) ?? '',
      initiatedBy: (json['initiated_by'] as String?) ?? '',
      status: (json['status'] as String?) ?? '',
      proposedSubtotalPkr: parseDouble(json['proposed_subtotal_pkr']),
      promisedEtaAt: parseDateTimeOrNull(json['promised_eta_at']),
      reasonNote: json['reason_note'] as String?,
      expiresAt: parseDateTime(json['expires_at']),
      respondedAt: parseDateTimeOrNull(json['responded_at']),
      createdAt: parseDateTime(json['created_at']),
      items: itemsRaw
          .whereType<Map<String, dynamic>>()
          .map(OrderProposalItem.fromJson)
          .toList(),
    );
  }
}

class OrderSummary {
  const OrderSummary({
    required this.id,
    required this.orderNumber,
    required this.sellerId,
    required this.shopNameEn,
    required this.shopNameUr,
    required this.orderStatus,
    required this.paymentStatus,
    required this.deliveryStatus,
    required this.fulfilmentType,
    required this.scheduleType,
    required this.itemsSubtotalPkr,
    required this.deliveryFeePkr,
    required this.platformFeePkr,
    required this.totalCodDuePkr,
    required this.itemCount,
    required this.complaintOpen,
    this.contactPhone,
    required this.phoneMasked,
    required this.createdAt,
    required this.updatedAt,
  });

  final String id;
  final String orderNumber;
  final String sellerId;
  final String shopNameEn;
  final String shopNameUr;
  final String orderStatus;
  final String paymentStatus;
  final String deliveryStatus;
  final String fulfilmentType;
  final String scheduleType;
  final double itemsSubtotalPkr;
  final double deliveryFeePkr;
  final double platformFeePkr;
  final double totalCodDuePkr;
  final int itemCount;
  final bool complaintOpen;
  final String? contactPhone;
  final bool phoneMasked;
  final DateTime createdAt;
  final DateTime updatedAt;

  String localizedShopName(String languageCode) =>
      languageCode == 'ur' && shopNameUr.isNotEmpty ? shopNameUr : shopNameEn;

  factory OrderSummary.fromJson(Map<String, dynamic> json) {
    return OrderSummary(
      id: (json['id'] as String?) ?? '',
      orderNumber: (json['order_number'] as String?) ?? '',
      sellerId: (json['seller_id'] as String?) ?? '',
      shopNameEn: (json['shop_name_en'] as String?) ?? '',
      shopNameUr: (json['shop_name_ur'] as String?) ?? '',
      orderStatus: (json['order_status'] as String?) ?? '',
      paymentStatus: (json['payment_status'] as String?) ?? '',
      deliveryStatus: (json['delivery_status'] as String?) ?? '',
      fulfilmentType: (json['fulfilment_type'] as String?) ?? 'DELIVERY',
      scheduleType: (json['schedule_type'] as String?) ?? 'IMMEDIATE',
      itemsSubtotalPkr: parseDouble(json['items_subtotal_pkr']),
      deliveryFeePkr: parseDouble(json['delivery_fee_pkr']),
      platformFeePkr: parseDouble(json['platform_fee_pkr']),
      totalCodDuePkr: parseDouble(json['total_cod_due_pkr']),
      itemCount: parseIntSafe(json['item_count']),
      complaintOpen: (json['complaint_open'] as bool?) ?? false,
      contactPhone: json['contact_phone'] as String?,
      phoneMasked: (json['phone_masked'] as bool?) ?? false,
      createdAt: parseDateTime(json['created_at']),
      updatedAt: parseDateTime(json['updated_at']),
    );
  }

  Map<String, dynamic> toJson() => {
        'id': id,
        'order_number': orderNumber,
        'seller_id': sellerId,
        'shop_name_en': shopNameEn,
        'shop_name_ur': shopNameUr,
        'order_status': orderStatus,
        'payment_status': paymentStatus,
        'delivery_status': deliveryStatus,
        'fulfilment_type': fulfilmentType,
        'schedule_type': scheduleType,
        'items_subtotal_pkr': itemsSubtotalPkr,
        'delivery_fee_pkr': deliveryFeePkr,
        'platform_fee_pkr': platformFeePkr,
        'total_cod_due_pkr': totalCodDuePkr,
        'item_count': itemCount,
        'complaint_open': complaintOpen,
        'contact_phone': contactPhone,
        'phone_masked': phoneMasked,
        'created_at': createdAt.toUtc().toIso8601String(),
        'updated_at': updatedAt.toUtc().toIso8601String(),
      };
}

class OrderDetail {
  const OrderDetail({
    required this.id,
    required this.orderNumber,
    required this.customerId,
    required this.sellerId,
    required this.cityId,
    required this.shopNameEn,
    required this.shopNameUr,
    required this.orderStatus,
    required this.paymentStatus,
    required this.deliveryStatus,
    required this.fulfilmentType,
    required this.scheduleType,
    this.promisedEtaAt,
    this.revisedEtaAt,
    required this.unavailablePref,
    this.customerContactPhone,
    this.contactPhone,
    required this.phoneMasked,
    this.deliveryAreaId,
    this.deliveryAddressSnapshot,
    this.pickupCode,
    required this.itemsSubtotalPkr,
    required this.deliveryFeePkr,
    required this.platformFeePkr,
    required this.totalCodDuePkr,
    this.collectedCashPkr,
    required this.complaintOpen,
    required this.canReview,
    this.prepCancelUsed = false,
    this.cancellationActor,
    this.cancellationReasonCode,
    this.cancellationNote,
    this.handedOverAt,
    this.issueWindowEndsAt,
    this.codDiscrepancy,
    required this.createdAt,
    required this.updatedAt,
    this.items = const [],
    this.statusHistory = const [],
    this.activeProposals = const [],
  });

  final String id;
  final String orderNumber;
  final String customerId;
  final String sellerId;
  final String cityId;
  final String shopNameEn;
  final String shopNameUr;
  final String orderStatus;
  final String paymentStatus;
  final String deliveryStatus;
  final String fulfilmentType;
  final String scheduleType;
  final DateTime? promisedEtaAt;
  final DateTime? revisedEtaAt;
  final String unavailablePref;
  final String? customerContactPhone;
  final String? contactPhone;
  final bool phoneMasked;
  final String? deliveryAreaId;
  final Map<String, dynamic>? deliveryAddressSnapshot;
  final String? pickupCode;
  final double itemsSubtotalPkr;
  final double deliveryFeePkr;
  final double platformFeePkr;
  final double totalCodDuePkr;
  final double? collectedCashPkr;
  final bool complaintOpen;
  final bool canReview;
  final bool prepCancelUsed;
  final String? cancellationActor;
  final String? cancellationReasonCode;
  final String? cancellationNote;
  final DateTime? handedOverAt;
  final DateTime? issueWindowEndsAt;
  final CodDiscrepancySummary? codDiscrepancy;
  final DateTime createdAt;
  final DateTime updatedAt;
  final List<OrderItemSnapshot> items;
  final List<OrderStatusHistoryEntry> statusHistory;
  final List<OrderChangeProposal> activeProposals;

  String localizedShopName(String languageCode) =>
      languageCode == 'ur' && shopNameUr.isNotEmpty ? shopNameUr : shopNameEn;

  bool get canCancel =>
      orderStatus == 'PLACED' ||
      orderStatus == 'ACCEPTED' ||
      (orderStatus == 'PREPARING' && !prepCancelUsed);

  bool get canConfirmReceived => orderStatus == 'DELIVERED_PENDING_CONFIRM';

  bool isWithinIssueWindow(DateTime now) {
    if (orderStatus != 'DELIVERED_PENDING_CONFIRM' &&
        orderStatus != 'COMPLETED') {
      return false;
    }
    final endsAt = issueWindowEndsAt;
    if (endsAt == null) return false;
    return now.toUtc().isBefore(endsAt.toUtc());
  }

  factory OrderDetail.fromJson(Map<String, dynamic> json) {
    final itemsRaw = (json['items'] as List<dynamic>?) ?? const [];
    final histRaw = (json['status_history'] as List<dynamic>?) ?? const [];
    final propRaw = (json['active_proposals'] as List<dynamic>?) ?? const [];
    final addrRaw = json['delivery_address_snapshot'];
    final discrepancyRaw = json['cod_discrepancy'];
    return OrderDetail(
      id: (json['id'] as String?) ?? '',
      orderNumber: (json['order_number'] as String?) ?? '',
      customerId: (json['customer_id'] as String?) ?? '',
      sellerId: (json['seller_id'] as String?) ?? '',
      cityId: (json['city_id'] as String?) ?? '',
      shopNameEn: (json['shop_name_en'] as String?) ?? '',
      shopNameUr: (json['shop_name_ur'] as String?) ?? '',
      orderStatus: (json['order_status'] as String?) ?? '',
      paymentStatus: (json['payment_status'] as String?) ?? '',
      deliveryStatus: (json['delivery_status'] as String?) ?? '',
      fulfilmentType: (json['fulfilment_type'] as String?) ?? 'DELIVERY',
      scheduleType: (json['schedule_type'] as String?) ?? 'IMMEDIATE',
      promisedEtaAt: parseDateTimeOrNull(json['promised_eta_at']),
      revisedEtaAt: parseDateTimeOrNull(json['revised_eta_at']),
      unavailablePref:
          (json['unavailable_pref'] as String?) ?? 'ASK_ME_FIRST',
      customerContactPhone: json['customer_contact_phone'] as String?,
      contactPhone: json['contact_phone'] as String?,
      phoneMasked: (json['phone_masked'] as bool?) ?? false,
      deliveryAreaId: json['delivery_area_id'] as String?,
      deliveryAddressSnapshot:
          addrRaw is Map<String, dynamic> ? addrRaw : null,
      pickupCode: json['pickup_code'] as String?,
      itemsSubtotalPkr: parseDouble(json['items_subtotal_pkr']),
      deliveryFeePkr: parseDouble(json['delivery_fee_pkr']),
      platformFeePkr: parseDouble(json['platform_fee_pkr']),
      totalCodDuePkr: parseDouble(json['total_cod_due_pkr']),
      collectedCashPkr: parseDoubleOrNull(json['collected_cash_pkr']),
      complaintOpen: (json['complaint_open'] as bool?) ?? false,
      canReview: (json['can_review'] as bool?) ?? false,
      prepCancelUsed: (json['prep_cancel_used'] as bool?) ?? false,
      cancellationActor: json['cancellation_actor'] as String?,
      cancellationReasonCode: json['cancellation_reason_code'] as String?,
      cancellationNote: json['cancellation_note'] as String?,
      handedOverAt: parseDateTimeOrNull(json['handed_over_at']),
      issueWindowEndsAt: parseDateTimeOrNull(json['issue_window_ends_at']),
      codDiscrepancy: discrepancyRaw is Map<String, dynamic>
          ? CodDiscrepancySummary.fromJson(discrepancyRaw)
          : null,
      createdAt: parseDateTime(json['created_at']),
      updatedAt: parseDateTime(json['updated_at']),
      items: itemsRaw
          .whereType<Map<String, dynamic>>()
          .map(OrderItemSnapshot.fromJson)
          .toList(),
      statusHistory: histRaw
          .whereType<Map<String, dynamic>>()
          .map(OrderStatusHistoryEntry.fromJson)
          .toList(),
      activeProposals: propRaw
          .whereType<Map<String, dynamic>>()
          .map(OrderChangeProposal.fromJson)
          .toList(),
    );
  }
}
