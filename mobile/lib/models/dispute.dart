import 'json_helpers.dart';

/// Allowed complaint types matching `backend/app/schemas/disputes.py`.
const List<String> kComplaintTypes = [
  'SPOILED_ITEM',
  'WRONG_WEIGHT',
  'MISSING_ITEM',
  'LATE_HANDOVER',
  'BEHAVIOR',
  'OTHER',
];

/// Maximum dispute evidence file size (5 MiB) matching `backend/app/services/storage.py`.
const int kMaxDisputeEvidenceBytes = 5 * 1024 * 1024;

/// Allowed dispute evidence MIME types matching `backend/app/services/storage.py`.
const Set<String> kAllowedDisputeEvidenceMimeTypes = {
  'image/jpeg',
  'image/png',
  'image/webp',
  'application/pdf',
};

class DisputeEvidenceUploadUrl {
  const DisputeEvidenceUploadUrl({
    required this.bucket,
    required this.storagePath,
    required this.uploadUrl,
    this.token,
    required this.expiresInSeconds,
  });

  final String bucket;
  final String storagePath;
  final String uploadUrl;
  final String? token;
  final int expiresInSeconds;

  factory DisputeEvidenceUploadUrl.fromJson(Map<String, dynamic> json) {
    return DisputeEvidenceUploadUrl(
      bucket: (json['bucket'] as String?) ?? 'dispute-evidence',
      storagePath: (json['storage_path'] as String?) ?? '',
      uploadUrl: (json['upload_url'] as String?) ?? '',
      token: json['token'] as String?,
      expiresInSeconds: parseIntSafe(json['expires_in_seconds'], 300),
    );
  }
}

class DisputeEvidenceFileInput {
  const DisputeEvidenceFileInput({
    required this.storagePath,
    required this.mimeType,
    required this.fileSizeBytes,
  });

  final String storagePath;
  final String mimeType;
  final int fileSizeBytes;

  Map<String, dynamic> toJson() => {
        'storage_path': storagePath,
        'mime_type': mimeType,
        'file_size_bytes': fileSizeBytes,
      };
}

class DisputeEvidenceFileItem {
  const DisputeEvidenceFileItem({
    required this.id,
    this.complaintId,
    this.codDiscrepancyId,
    required this.uploadedBy,
    required this.storagePath,
    required this.mimeType,
    required this.fileSizeBytes,
    required this.createdAt,
  });

  final String id;
  final String? complaintId;
  final String? codDiscrepancyId;
  final String uploadedBy;
  final String storagePath;
  final String mimeType;
  final int fileSizeBytes;
  final DateTime createdAt;

  factory DisputeEvidenceFileItem.fromJson(Map<String, dynamic> json) {
    return DisputeEvidenceFileItem(
      id: (json['id'] as String?) ?? '',
      complaintId: json['complaint_id'] as String?,
      codDiscrepancyId: json['cod_discrepancy_id'] as String?,
      uploadedBy: (json['uploaded_by'] as String?) ?? '',
      storagePath: (json['storage_path'] as String?) ?? '',
      mimeType: (json['mime_type'] as String?) ?? '',
      fileSizeBytes: parseIntSafe(json['file_size_bytes']),
      createdAt: parseDateTime(json['created_at']),
    );
  }
}

class DisputeEvidenceSignedUrl {
  const DisputeEvidenceSignedUrl({
    required this.evidenceId,
    required this.bucket,
    required this.storagePath,
    required this.signedUrl,
    required this.expiresInSeconds,
  });

  final String evidenceId;
  final String bucket;
  final String storagePath;
  final String signedUrl;
  final int expiresInSeconds;

  factory DisputeEvidenceSignedUrl.fromJson(Map<String, dynamic> json) {
    return DisputeEvidenceSignedUrl(
      evidenceId: (json['evidence_id'] as String?) ?? '',
      bucket: (json['bucket'] as String?) ?? 'dispute-evidence',
      storagePath: (json['storage_path'] as String?) ?? '',
      signedUrl: (json['signed_url'] as String?) ?? '',
      expiresInSeconds: parseIntSafe(json['expires_in_seconds'], 300),
    );
  }
}

class DisputeEvidenceDeleteResult {
  const DisputeEvidenceDeleteResult({
    required this.deleted,
    required this.evidenceId,
  });

  final bool deleted;
  final String evidenceId;

  factory DisputeEvidenceDeleteResult.fromJson(Map<String, dynamic> json) {
    return DisputeEvidenceDeleteResult(
      deleted: (json['deleted'] as bool?) ?? true,
      evidenceId: (json['evidence_id'] as String?) ?? '',
    );
  }
}

class CodDiscrepancySummary {
  const CodDiscrepancySummary({
    required this.id,
    required this.orderId,
    required this.reportedBy,
    required this.reportedByRole,
    required this.expectedCashPkr,
    required this.claimedCashPkr,
    required this.description,
    required this.status,
    this.adminAdjustedCashPkr,
    this.adminVerdictNotes,
    this.resolvedBy,
    this.resolvedAt,
    required this.createdAt,
    required this.updatedAt,
  });

  final String id;
  final String orderId;
  final String reportedBy;
  final String reportedByRole;
  final double expectedCashPkr;
  final double claimedCashPkr;
  final String description;
  final String status;
  final double? adminAdjustedCashPkr;
  final String? adminVerdictNotes;
  final String? resolvedBy;
  final DateTime? resolvedAt;
  final DateTime createdAt;
  final DateTime updatedAt;

  factory CodDiscrepancySummary.fromJson(Map<String, dynamic> json) {
    return CodDiscrepancySummary(
      id: (json['id'] as String?) ?? '',
      orderId: (json['order_id'] as String?) ?? '',
      reportedBy: (json['reported_by'] as String?) ?? '',
      reportedByRole: (json['reported_by_role'] as String?) ?? '',
      expectedCashPkr: parseDouble(json['expected_cash_pkr']),
      claimedCashPkr: parseDouble(json['claimed_cash_pkr']),
      description: (json['description'] as String?) ?? '',
      status: (json['status'] as String?) ?? '',
      adminAdjustedCashPkr: parseDoubleOrNull(json['admin_adjusted_cash_pkr']),
      adminVerdictNotes: json['admin_verdict_notes'] as String?,
      resolvedBy: json['resolved_by'] as String?,
      resolvedAt: parseDateTimeOrNull(json['resolved_at']),
      createdAt: parseDateTime(json['created_at']),
      updatedAt: parseDateTime(json['updated_at']),
    );
  }
}

class OrderComplaint {
  const OrderComplaint({
    required this.id,
    required this.orderId,
    required this.customerId,
    required this.sellerId,
    required this.complaintType,
    required this.description,
    this.sellerResponse,
    required this.status,
    this.adminVerdictNotes,
    this.resolvedBy,
    this.resolvedAt,
    required this.createdAt,
    required this.updatedAt,
    this.evidenceFiles = const [],
  });

  final String id;
  final String orderId;
  final String customerId;
  final String sellerId;
  final String complaintType;
  final String description;
  final String? sellerResponse;
  final String status;
  final String? adminVerdictNotes;
  final String? resolvedBy;
  final DateTime? resolvedAt;
  final DateTime createdAt;
  final DateTime updatedAt;
  final List<DisputeEvidenceFileItem> evidenceFiles;

  OrderComplaint copyWith({
    String? sellerResponse,
    String? status,
    List<DisputeEvidenceFileItem>? evidenceFiles,
  }) {
    return OrderComplaint(
      id: id,
      orderId: orderId,
      customerId: customerId,
      sellerId: sellerId,
      complaintType: complaintType,
      description: description,
      sellerResponse: sellerResponse ?? this.sellerResponse,
      status: status ?? this.status,
      adminVerdictNotes: adminVerdictNotes,
      resolvedBy: resolvedBy,
      resolvedAt: resolvedAt,
      createdAt: createdAt,
      updatedAt: updatedAt,
      evidenceFiles: evidenceFiles ?? this.evidenceFiles,
    );
  }

  factory OrderComplaint.fromJson(Map<String, dynamic> json) {
    final rawEvidence = (json['evidence_files'] as List<dynamic>?) ?? const [];
    return OrderComplaint(
      id: (json['id'] as String?) ?? '',
      orderId: (json['order_id'] as String?) ?? '',
      customerId: (json['customer_id'] as String?) ?? '',
      sellerId: (json['seller_id'] as String?) ?? '',
      complaintType: (json['complaint_type'] as String?) ?? 'OTHER',
      description: (json['description'] as String?) ?? '',
      sellerResponse: json['seller_response'] as String?,
      status: (json['status'] as String?) ?? 'OPEN',
      adminVerdictNotes: json['admin_verdict_notes'] as String?,
      resolvedBy: json['resolved_by'] as String?,
      resolvedAt: parseDateTimeOrNull(json['resolved_at']),
      createdAt: parseDateTime(json['created_at']),
      updatedAt: parseDateTime(json['updated_at']),
      evidenceFiles: rawEvidence
          .whereType<Map<String, dynamic>>()
          .map(DisputeEvidenceFileItem.fromJson)
          .toList(),
    );
  }
}

class CodDiscrepancy {
  const CodDiscrepancy({
    required this.id,
    required this.orderId,
    required this.reportedBy,
    required this.reportedByRole,
    required this.expectedCashPkr,
    required this.claimedCashPkr,
    required this.description,
    required this.status,
    this.adminAdjustedCashPkr,
    this.adminVerdictNotes,
    this.resolvedBy,
    this.resolvedAt,
    required this.createdAt,
    required this.updatedAt,
    this.evidenceFiles = const [],
  });

  final String id;
  final String orderId;
  final String reportedBy;
  final String reportedByRole;
  final double expectedCashPkr;
  final double claimedCashPkr;
  final String description;
  final String status;
  final double? adminAdjustedCashPkr;
  final String? adminVerdictNotes;
  final String? resolvedBy;
  final DateTime? resolvedAt;
  final DateTime createdAt;
  final DateTime updatedAt;
  final List<DisputeEvidenceFileItem> evidenceFiles;

  CodDiscrepancy copyWith({
    List<DisputeEvidenceFileItem>? evidenceFiles,
  }) {
    return CodDiscrepancy(
      id: id,
      orderId: orderId,
      reportedBy: reportedBy,
      reportedByRole: reportedByRole,
      expectedCashPkr: expectedCashPkr,
      claimedCashPkr: claimedCashPkr,
      description: description,
      status: status,
      adminAdjustedCashPkr: adminAdjustedCashPkr,
      adminVerdictNotes: adminVerdictNotes,
      resolvedBy: resolvedBy,
      resolvedAt: resolvedAt,
      createdAt: createdAt,
      updatedAt: updatedAt,
      evidenceFiles: evidenceFiles ?? this.evidenceFiles,
    );
  }

  factory CodDiscrepancy.fromJson(Map<String, dynamic> json) {
    final rawEvidence = (json['evidence_files'] as List<dynamic>?) ?? const [];
    return CodDiscrepancy(
      id: (json['id'] as String?) ?? '',
      orderId: (json['order_id'] as String?) ?? '',
      reportedBy: (json['reported_by'] as String?) ?? '',
      reportedByRole: (json['reported_by_role'] as String?) ?? '',
      expectedCashPkr: parseDouble(json['expected_cash_pkr']),
      claimedCashPkr: parseDouble(json['claimed_cash_pkr']),
      description: (json['description'] as String?) ?? '',
      status: (json['status'] as String?) ?? 'OPEN',
      adminAdjustedCashPkr: parseDoubleOrNull(json['admin_adjusted_cash_pkr']),
      adminVerdictNotes: json['admin_verdict_notes'] as String?,
      resolvedBy: json['resolved_by'] as String?,
      resolvedAt: parseDateTimeOrNull(json['resolved_at']),
      createdAt: parseDateTime(json['created_at']),
      updatedAt: parseDateTime(json['updated_at']),
      evidenceFiles: rawEvidence
          .whereType<Map<String, dynamic>>()
          .map(DisputeEvidenceFileItem.fromJson)
          .toList(),
    );
  }
}

class VerifiedReview {
  const VerifiedReview({
    required this.id,
    required this.orderId,
    required this.customerId,
    required this.sellerId,
    required this.rating,
    this.commentText,
    this.imagePaths = const [],
    required this.moderationStatus,
    required this.createdAt,
  });

  final String id;
  final String orderId;
  final String customerId;
  final String sellerId;
  final int rating;
  final String? commentText;
  final List<String> imagePaths;
  final String moderationStatus;
  final DateTime createdAt;

  factory VerifiedReview.fromJson(Map<String, dynamic> json) {
    final rawImages = (json['image_paths'] as List<dynamic>?) ?? const [];
    return VerifiedReview(
      id: (json['id'] as String?) ?? '',
      orderId: (json['order_id'] as String?) ?? '',
      customerId: (json['customer_id'] as String?) ?? '',
      sellerId: (json['seller_id'] as String?) ?? '',
      rating: parseIntSafe(json['rating'], 5),
      commentText: json['comment_text'] as String?,
      imagePaths: rawImages.whereType<String>().toList(),
      moderationStatus: (json['moderation_status'] as String?) ?? 'VISIBLE',
      createdAt: parseDateTime(json['created_at']),
    );
  }
}
