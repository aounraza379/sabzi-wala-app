import 'package:flutter/foundation.dart';

import '../core/api_client.dart';
import '../core/api_error.dart';
import '../models/dispute.dart';

/// State manager for Disputes (Complaints & COD Discrepancies), Evidence Files,
/// and Verified Order Reviews.
class DisputeReviewState extends ChangeNotifier {
  DisputeReviewState({
    required this._apiClient,
    this._isAuthenticated = false,
  });

  final ApiClient _apiClient;
  bool _isAuthenticated;

  bool _isBusy = false;
  String? _errorMessage;
  String? _errorCode;

  final Map<String, OrderComplaint> _complaintsByOrderId = {};
  final Map<String, OrderComplaint> _complaintsById = {};
  final Map<String, CodDiscrepancy> _discrepanciesByOrderId = {};
  final Map<String, VerifiedReview> _reviewsByOrderId = {};
  final Map<String, DisputeEvidenceSignedUrl> _signedUrlsByEvidenceId = {};

  bool get isAuthenticated => _isAuthenticated;
  bool get isBusy => _isBusy;
  String? get errorMessage => _errorMessage;
  String? get errorCode => _errorCode;

  OrderComplaint? complaintForOrder(String orderId) =>
      _complaintsByOrderId[orderId];

  OrderComplaint? complaintById(String complaintId) =>
      _complaintsById[complaintId];

  CodDiscrepancy? discrepancyForOrder(String orderId) =>
      _discrepanciesByOrderId[orderId];

  VerifiedReview? reviewForOrder(String orderId) => _reviewsByOrderId[orderId];

  DisputeEvidenceSignedUrl? cachedSignedUrl(String evidenceId) =>
      _signedUrlsByEvidenceId[evidenceId];

  void setAuthenticated(bool value) {
    if (_isAuthenticated == value) return;
    _isAuthenticated = value;
    if (!value) {
      _complaintsByOrderId.clear();
      _complaintsById.clear();
      _discrepanciesByOrderId.clear();
      _reviewsByOrderId.clear();
      _signedUrlsByEvidenceId.clear();
      _errorMessage = null;
      _errorCode = null;
    }
    notifyListeners();
  }

  void clearError() {
    if (_errorMessage != null || _errorCode != null) {
      _errorMessage = null;
      _errorCode = null;
      notifyListeners();
    }
  }

  void _setError(Object err) {
    if (err is ApiError) {
      _errorMessage = err.message;
      _errorCode = err.code;
    } else {
      _errorMessage = err.toString();
      _errorCode = null;
    }
  }

  /// Validates MIME type and size (<= 5 MiB), requests a signed upload URL,
  /// uploads bytes via PUT, and returns metadata for attaching to a dispute.
  Future<DisputeEvidenceFileInput?> uploadEvidence({
    required List<int> bytes,
    required String mimeType,
    String? orderId,
  }) async {
    final normalizedMime = mimeType.trim().toLowerCase();
    if (!kAllowedDisputeEvidenceMimeTypes.contains(normalizedMime)) {
      _errorCode = 'UNSUPPORTED_MEDIA_TYPE';
      _errorMessage =
          'Unsupported media type. Allowed: JPEG, PNG, WebP, or PDF.';
      notifyListeners();
      return null;
    }
    if (bytes.isEmpty) {
      _errorCode = 'VALIDATION_ERROR';
      _errorMessage = 'Selected file is empty.';
      notifyListeners();
      return null;
    }
    if (bytes.length > kMaxDisputeEvidenceBytes) {
      _errorCode = 'FILE_TOO_LARGE';
      _errorMessage = 'Evidence file exceeds the 5 MB maximum size.';
      notifyListeners();
      return null;
    }

    _isBusy = true;
    _errorMessage = null;
    _errorCode = null;
    notifyListeners();
    try {
      final upload = await _apiClient.createDisputeEvidenceUploadUrl(
        mimeType: normalizedMime,
        fileSizeBytes: bytes.length,
        orderId: orderId,
      );
      await _apiClient.uploadToSignedUrl(
        upload.uploadUrl,
        bytes,
        normalizedMime,
      );
      return DisputeEvidenceFileInput(
        storagePath: upload.storagePath,
        mimeType: normalizedMime,
        fileSizeBytes: bytes.length,
      );
    } catch (err) {
      _setError(err);
      return null;
    } finally {
      _isBusy = false;
      notifyListeners();
    }
  }

  /// Fetches a short-lived signed download URL for previewing private evidence.
  Future<DisputeEvidenceSignedUrl?> fetchEvidenceSignedUrl(
    String evidenceId,
  ) async {
    _isBusy = true;
    _errorMessage = null;
    _errorCode = null;
    notifyListeners();
    try {
      final result = await _apiClient.getDisputeEvidenceSignedUrl(evidenceId);
      _signedUrlsByEvidenceId[evidenceId] = result;
      return result;
    } catch (err) {
      _setError(err);
      return null;
    } finally {
      _isBusy = false;
      notifyListeners();
    }
  }

  /// Deletes an uploaded dispute evidence file (while parent dispute is OPEN).
  Future<bool> deleteEvidence(String evidenceId) async {
    _isBusy = true;
    _errorMessage = null;
    _errorCode = null;
    notifyListeners();
    try {
      await _apiClient.deleteDisputeEvidence(evidenceId);
      _signedUrlsByEvidenceId.remove(evidenceId);
      for (final entry in _complaintsByOrderId.entries.toList()) {
        final filtered = entry.value.evidenceFiles
            .where((f) => f.id != evidenceId)
            .toList();
        if (filtered.length != entry.value.evidenceFiles.length) {
          final updated = entry.value.copyWith(evidenceFiles: filtered);
          _complaintsByOrderId[entry.key] = updated;
          _complaintsById[updated.id] = updated;
        }
      }
      for (final entry in _discrepanciesByOrderId.entries.toList()) {
        final filtered = entry.value.evidenceFiles
            .where((f) => f.id != evidenceId)
            .toList();
        if (filtered.length != entry.value.evidenceFiles.length) {
          _discrepanciesByOrderId[entry.key] =
              entry.value.copyWith(evidenceFiles: filtered);
        }
      }
      return true;
    } catch (err) {
      _setError(err);
      return false;
    } finally {
      _isBusy = false;
      notifyListeners();
    }
  }

  /// Files a customer complaint within the 2h post-handover issue window.
  Future<OrderComplaint?> submitComplaint(
    String orderId, {
    required String complaintType,
    required String description,
    List<DisputeEvidenceFileInput> evidenceFiles = const [],
  }) async {
    _isBusy = true;
    _errorMessage = null;
    _errorCode = null;
    notifyListeners();
    try {
      final created = await _apiClient.createOrderComplaint(
        orderId,
        complaintType: complaintType,
        description: description,
        evidenceFiles: evidenceFiles,
      );
      _complaintsByOrderId[orderId] = created;
      _complaintsById[created.id] = created;
      return created;
    } catch (err) {
      _setError(err);
      return null;
    } finally {
      _isBusy = false;
      notifyListeners();
    }
  }

  /// Files a customer COD discrepancy within the 2h post-handover issue window.
  Future<CodDiscrepancy?> submitCodDiscrepancy(
    String orderId, {
    required double claimedCashPkr,
    required String description,
    List<DisputeEvidenceFileInput> evidenceFiles = const [],
  }) async {
    _isBusy = true;
    _errorMessage = null;
    _errorCode = null;
    notifyListeners();
    try {
      final created = await _apiClient.createCodDiscrepancy(
        orderId,
        claimedCashPkr: claimedCashPkr,
        description: description,
        evidenceFiles: evidenceFiles,
      );
      _discrepanciesByOrderId[orderId] = created;
      return created;
    } catch (err) {
      _setError(err);
      return null;
    } finally {
      _isBusy = false;
      notifyListeners();
    }
  }

  /// Appends a customer note and optional evidence to a seller-filed COD discrepancy.
  Future<CodDiscrepancy?> submitCodCustomerNote(
    String orderId, {
    required String note,
    List<DisputeEvidenceFileInput> evidenceFiles = const [],
  }) async {
    _isBusy = true;
    _errorMessage = null;
    _errorCode = null;
    notifyListeners();
    try {
      final updated = await _apiClient.addCodDiscrepancyCustomerNote(
        orderId,
        note: note,
        evidenceFiles: evidenceFiles,
      );
      _discrepanciesByOrderId[orderId] = updated;
      return updated;
    } catch (err) {
      _setError(err);
      return null;
    } finally {
      _isBusy = false;
      notifyListeners();
    }
  }

  /// Submits a seller's response and optional evidence to an open complaint.
  Future<OrderComplaint?> submitSellerComplaintResponse(
    String complaintId, {
    required String sellerResponse,
    List<DisputeEvidenceFileInput> evidenceFiles = const [],
  }) async {
    _isBusy = true;
    _errorMessage = null;
    _errorCode = null;
    notifyListeners();
    try {
      final updated = await _apiClient.submitComplaintSellerResponse(
        complaintId,
        sellerResponse: sellerResponse,
        evidenceFiles: evidenceFiles,
      );
      _complaintsById[updated.id] = updated;
      _complaintsByOrderId[updated.orderId] = updated;
      return updated;
    } catch (err) {
      _setError(err);
      return null;
    } finally {
      _isBusy = false;
      notifyListeners();
    }
  }

  /// Submits a verified 1–5 star review for a completed order.
  Future<VerifiedReview?> submitReview(
    String orderId, {
    required int rating,
    String? commentText,
    List<String> imagePaths = const [],
  }) async {
    _isBusy = true;
    _errorMessage = null;
    _errorCode = null;
    notifyListeners();
    try {
      final review = await _apiClient.createOrderReview(
        orderId,
        rating: rating,
        commentText: commentText,
        imagePaths: imagePaths,
      );
      _reviewsByOrderId[orderId] = review;
      return review;
    } catch (err) {
      _setError(err);
      return null;
    } finally {
      _isBusy = false;
      notifyListeners();
    }
  }
}
