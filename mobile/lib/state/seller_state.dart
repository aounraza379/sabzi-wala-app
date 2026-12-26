import 'dart:typed_data';

import 'package:flutter/material.dart';

import '../core/api_client.dart';
import '../core/api_error.dart';
import '../models/discovery.dart';
import '../models/seller.dart';
import '../services/local_cache_service.dart';

/// Manages Seller Mode state: onboarding, verification docs, shop setup,
/// catalogue/stock, and 5-tab order fulfilment + COD handover.
class SellerState extends ChangeNotifier {
  SellerState({
    required this._apiClient,
    this._isAuthenticated = false,
    LocalCacheService? cacheService,
  }) : _cacheService = cacheService ?? const LocalCacheService();

  final ApiClient _apiClient;
  final LocalCacheService _cacheService;
  bool _isAuthenticated;

  bool _isBusy = false;
  bool _isLoadingProfile = false;
  bool _isLoadingCatalogue = false;
  bool _isLoadingOrders = false;
  bool _isLoadingOrderDetail = false;
  String? _errorMessage;
  String? _errorCode;

  // Geography helpers (for onboarding & service areas)
  List<City> _cities = const [];
  List<Area> _cityAreas = const [];

  // Onboarding / Verification docs
  final List<VerificationDocumentInput> _uploadedDocs = [];

  // Shop setup
  SellerProfile? _profile;

  // Catalogue
  List<SellerCategory> _categories = const [];
  List<GlobalProduct> _globalProducts = const [];
  List<SellerListing> _listings = const [];

  // Orders
  final Map<SellerOrderTab, List<SellerOrderSummary>> _ordersByTab = {};
  SellerOrderDetail? _selectedOrder;

  bool get isAuthenticated => _isAuthenticated;
  bool get isBusy => _isBusy;
  bool get isLoadingProfile => _isLoadingProfile;
  bool get isLoadingCatalogue => _isLoadingCatalogue;
  bool get isLoadingOrders => _isLoadingOrders;
  bool get isLoadingOrderDetail => _isLoadingOrderDetail;
  String? get errorMessage => _errorMessage;
  String? get errorCode => _errorCode;

  List<City> get cities => _cities;
  List<Area> get cityAreas => _cityAreas;
  List<VerificationDocumentInput> get uploadedDocs =>
      List.unmodifiable(_uploadedDocs);
  SellerProfile? get profile => _profile;
  List<SellerCategory> get categories => _categories;
  List<GlobalProduct> get globalProducts => _globalProducts;
  List<SellerListing> get listings => _listings;
  SellerOrderDetail? get selectedOrder => _selectedOrder;

  List<SellerOrderSummary> ordersForTab(SellerOrderTab tab) =>
      _ordersByTab[tab] ?? const [];

  void clearError() {
    if (_errorMessage != null || _errorCode != null) {
      _errorMessage = null;
      _errorCode = null;
      notifyListeners();
    }
  }

  void setAuthenticated(bool value) {
    if (_isAuthenticated == value) {
      return;
    }
    _isAuthenticated = value;
    if (!value) {
      _profile = null;
      _categories = const [];
      _globalProducts = const [];
      _listings = const [];
      _ordersByTab.clear();
      _selectedOrder = null;
      _uploadedDocs.clear();
      _errorMessage = null;
      _errorCode = null;
    }
    notifyListeners();
  }

  void _captureError(Object err) {
    if (err is ApiError) {
      _errorCode = err.code;
      _errorMessage = err.friendlyMessage;
    } else {
      _errorCode = null;
      _errorMessage = err.toString();
    }
  }

  // ---------------------------------------------------------------------------
  // Geography helpers
  // ---------------------------------------------------------------------------

  Future<void> loadCities() async {
    try {
      _cities = await _apiClient.getCities();
      notifyListeners();
    } catch (err) {
      _captureError(err);
      notifyListeners();
    }
  }

  Future<void> loadCityAreas(String cityId) async {
    try {
      _cityAreas = await _apiClient.getCityAreas(cityId);
      notifyListeners();
    } catch (err) {
      _captureError(err);
      notifyListeners();
    }
  }

  // ---------------------------------------------------------------------------
  // Onboarding & Verification Documents
  // ---------------------------------------------------------------------------

  Future<VerificationDocumentInput?> uploadVerificationDoc({
    required String docType,
    required String mimeType,
    required List<int> bytes,
  }) async {
    _isBusy = true;
    _errorMessage = null;
    _errorCode = null;
    notifyListeners();

    try {
      final uploadInfo = await _apiClient.requestOnboardingUploadUrl(
        docType: docType,
        mimeType: mimeType,
        fileSizeBytes: bytes.length,
      );
      await _apiClient.uploadToSignedUrl(
        uploadInfo.uploadUrl,
        bytes,
        mimeType,
      );
      final doc = VerificationDocumentInput(
        docType: docType,
        storagePath: uploadInfo.storagePath,
        mimeType: mimeType,
        fileSizeBytes: bytes.length,
        previewBytes: Uint8List.fromList(bytes),
      );
      _uploadedDocs.add(doc);
      return doc;
    } catch (err) {
      _captureError(err);
      return null;
    } finally {
      _isBusy = false;
      notifyListeners();
    }
  }

  void removeUploadedDoc(int index) {
    if (index >= 0 && index < _uploadedDocs.length) {
      _uploadedDocs.removeAt(index);
      notifyListeners();
    }
  }

  void clearUploadedDocs() {
    _uploadedDocs.clear();
    notifyListeners();
  }

  Future<bool> submitOnboarding({
    required String cityId,
    required String areaId,
    required String shopNameEn,
    required String shopNameUr,
    required String ownerFullName,
    required String contactPhone,
    required String shopAddress,
    required double lat,
    required double lng,
    required bool pickupEnabled,
    required bool deliveryEnabled,
    double? maxDeliveryRadiusKm,
    double defaultDeliveryFeePkr = 0,
    double? minOrderAmountPkr,
    String? requestReason,
  }) async {
    _isBusy = true;
    _errorMessage = null;
    _errorCode = null;
    notifyListeners();

    try {
      await _apiClient.submitSellerOnboarding(
        cityId: cityId,
        areaId: areaId,
        shopNameEn: shopNameEn,
        shopNameUr: shopNameUr,
        ownerFullName: ownerFullName,
        contactPhone: contactPhone,
        shopAddress: shopAddress,
        lat: lat,
        lng: lng,
        pickupEnabled: pickupEnabled,
        deliveryEnabled: deliveryEnabled,
        maxDeliveryRadiusKm: maxDeliveryRadiusKm,
        defaultDeliveryFeePkr: defaultDeliveryFeePkr,
        minOrderAmountPkr: minOrderAmountPkr,
        documents: List<VerificationDocumentInput>.from(_uploadedDocs),
        requestReason: requestReason,
      );
      _uploadedDocs.clear();
      return true;
    } catch (err) {
      _captureError(err);
      return false;
    } finally {
      _isBusy = false;
      notifyListeners();
    }
  }

  Future<bool> submitAdditionalDocs({String? requestReason}) async {
    _isBusy = true;
    _errorMessage = null;
    _errorCode = null;
    notifyListeners();

    try {
      await _apiClient.submitAdditionalVerification(
        documents: List<VerificationDocumentInput>.from(_uploadedDocs),
        requestReason: requestReason,
      );
      _uploadedDocs.clear();
      return true;
    } catch (err) {
      _captureError(err);
      return false;
    } finally {
      _isBusy = false;
      notifyListeners();
    }
  }

  // ---------------------------------------------------------------------------
  // Profile, Availability, Opening Hours & Service Areas
  // ---------------------------------------------------------------------------

  Future<void> loadProfile() async {
    _isLoadingProfile = true;
    _errorMessage = null;
    _errorCode = null;
    notifyListeners();

    try {
      final loaded = await _apiClient.getSellerProfile();
      _profile = loaded;
      if (loaded.cityId.isNotEmpty) {
        try {
          _cityAreas = await _apiClient.getCityAreas(loaded.cityId);
        } catch (_) {
          // Non-fatal if area list fails in isolation.
        }
      }
    } catch (err) {
      _captureError(err);
    } finally {
      _isLoadingProfile = false;
      notifyListeners();
    }
  }

  Future<bool> updateProfile({
    String? shopNameEn,
    String? shopNameUr,
    String? contactPhone,
    bool? pickupEnabled,
    bool? deliveryEnabled,
    double? defaultDeliveryFeePkr,
    double? maxDeliveryRadiusKm,
    double? minOrderAmountPkr,
    String? shopImagePath,
    bool clearShopImage = false,
  }) async {
    _isBusy = true;
    _errorMessage = null;
    _errorCode = null;
    notifyListeners();

    try {
      await _apiClient.patchSellerProfile(
        shopNameEn: shopNameEn,
        shopNameUr: shopNameUr,
        contactPhone: contactPhone,
        pickupEnabled: pickupEnabled,
        deliveryEnabled: deliveryEnabled,
        defaultDeliveryFeePkr: defaultDeliveryFeePkr,
        maxDeliveryRadiusKm: maxDeliveryRadiusKm,
        minOrderAmountPkr: minOrderAmountPkr,
        shopImagePath: shopImagePath,
        clearShopImage: clearShopImage,
      );
      _profile = await _apiClient.getSellerProfile();
      return true;
    } catch (err) {
      _captureError(err);
      return false;
    } finally {
      _isBusy = false;
      notifyListeners();
    }
  }

  Future<bool> uploadAndSaveShopImage({
    required Uint8List bytes,
    required String mimeType,
  }) async {
    _isBusy = true;
    _errorMessage = null;
    _errorCode = null;
    notifyListeners();

    try {
      final uploadInfo = await _apiClient.requestShopImageUploadUrl(
        mimeType: mimeType,
        fileSizeBytes: bytes.length,
      );
      await _apiClient.uploadToSignedUrl(
        uploadInfo.uploadUrl,
        bytes,
        mimeType,
      );
      await _apiClient.patchSellerProfile(
        shopImagePath: uploadInfo.storagePath,
      );
      _profile = await _apiClient.getSellerProfile();
      return true;
    } catch (err) {
      _captureError(err);
      return false;
    } finally {
      _isBusy = false;
      notifyListeners();
    }
  }

  Future<bool> updateAvailability({
    bool? isManuallyOpen,
    DateTime? tempClosedUntil,
    bool clearTempClosedUntil = false,
    String? tempCloseReason,
    String? vacationStartDate,
    String? vacationEndDate,
    bool clearVacation = false,
  }) async {
    _isBusy = true;
    _errorMessage = null;
    _errorCode = null;
    notifyListeners();

    try {
      await _apiClient.patchSellerAvailability(
        isManuallyOpen: isManuallyOpen,
        tempClosedUntil: tempClosedUntil,
        clearTempClosedUntil: clearTempClosedUntil,
        tempCloseReason: tempCloseReason,
        vacationStartDate: vacationStartDate,
        vacationEndDate: vacationEndDate,
        clearVacation: clearVacation,
      );
      _profile = await _apiClient.getSellerProfile();
      return true;
    } catch (err) {
      _captureError(err);
      return false;
    } finally {
      _isBusy = false;
      notifyListeners();
    }
  }

  Future<bool> saveOpeningHours(List<SellerOpeningHour> slots) async {
    _isBusy = true;
    _errorMessage = null;
    _errorCode = null;
    notifyListeners();

    try {
      await _apiClient.putSellerOpeningHours(slots);
      _profile = await _apiClient.getSellerProfile();
      return true;
    } catch (err) {
      _captureError(err);
      return false;
    } finally {
      _isBusy = false;
      notifyListeners();
    }
  }

  Future<bool> saveServiceAreas(List<SellerServiceArea> areas) async {
    _isBusy = true;
    _errorMessage = null;
    _errorCode = null;
    notifyListeners();

    try {
      await _apiClient.putSellerServiceAreas(areas);
      _profile = await _apiClient.getSellerProfile();
      return true;
    } catch (err) {
      _captureError(err);
      return false;
    } finally {
      _isBusy = false;
      notifyListeners();
    }
  }

  // ---------------------------------------------------------------------------
  // Catalogue & Stock
  // ---------------------------------------------------------------------------

  Future<void> loadCatalogue({bool silent = false}) async {
    if (_categories.isEmpty && _listings.isEmpty) {
      final cached = await _cacheService.loadSellerCatalogue();
      if (cached != null &&
          (cached.categories.isNotEmpty || cached.listings.isNotEmpty)) {
        _categories = cached.categories;
        _listings = cached.listings;
        notifyListeners();
      }
    }

    final hasData = _categories.isNotEmpty || _listings.isNotEmpty;
    if (!silent && !hasData) {
      _isLoadingCatalogue = true;
      _errorMessage = null;
      _errorCode = null;
      notifyListeners();
    } else if (!silent) {
      _errorMessage = null;
      _errorCode = null;
    }

    try {
      final results = await Future.wait([
        _apiClient.getSellerCategories(),
        _apiClient.getSellerListings(),
      ]);
      _categories = results[0] as List<SellerCategory>;
      _listings = results[1] as List<SellerListing>;
      await _cacheService.saveSellerCatalogue(
        categories: _categories,
        listings: _listings,
      );
    } catch (err) {
      if (!silent) {
        _captureError(err);
      }
    } finally {
      _isLoadingCatalogue = false;
      notifyListeners();
    }
  }

  Future<bool> createCategory({
    required String nameEn,
    required String nameUr,
    int displayOrder = 0,
  }) async {
    _isBusy = true;
    _errorMessage = null;
    _errorCode = null;
    notifyListeners();

    try {
      await _apiClient.createSellerCategory(
        nameEn: nameEn,
        nameUr: nameUr,
        displayOrder: displayOrder,
      );
      _categories = await _apiClient.getSellerCategories();
      return true;
    } catch (err) {
      _captureError(err);
      return false;
    } finally {
      _isBusy = false;
      notifyListeners();
    }
  }

  Future<bool> updateCategory(
    String categoryId, {
    String? nameEn,
    String? nameUr,
    int? displayOrder,
    bool? isActive,
  }) async {
    _isBusy = true;
    _errorMessage = null;
    _errorCode = null;
    notifyListeners();

    try {
      await _apiClient.patchSellerCategory(
        categoryId,
        nameEn: nameEn,
        nameUr: nameUr,
        displayOrder: displayOrder,
        isActive: isActive,
      );
      _categories = await _apiClient.getSellerCategories();
      return true;
    } catch (err) {
      _captureError(err);
      return false;
    } finally {
      _isBusy = false;
      notifyListeners();
    }
  }

  Future<bool> deleteCategory(String categoryId) async {
    _isBusy = true;
    _errorMessage = null;
    _errorCode = null;
    notifyListeners();

    try {
      await _apiClient.deleteSellerCategory(categoryId);
      _categories = await _apiClient.getSellerCategories();
      return true;
    } catch (err) {
      _captureError(err);
      return false;
    } finally {
      _isBusy = false;
      notifyListeners();
    }
  }

  Future<void> searchGlobalProducts({String? query}) async {
    _isBusy = true;
    _errorMessage = null;
    _errorCode = null;
    notifyListeners();

    try {
      _globalProducts = await _apiClient.getGlobalProducts(query: query);
    } catch (err) {
      _captureError(err);
    } finally {
      _isBusy = false;
      notifyListeners();
    }
  }

  Future<List<GlobalProduct>> loadAllGlobalProducts({String? query}) async {
    _isBusy = true;
    _errorMessage = null;
    _errorCode = null;
    notifyListeners();

    try {
      _globalProducts = await _apiClient.getAllGlobalProducts(query: query);
      return _globalProducts;
    } catch (err) {
      _captureError(err);
      return _globalProducts;
    } finally {
      _isBusy = false;
      notifyListeners();
    }
  }

  Future<bool> submitGlobalProductSuggestion({
    String? sourceListingId,
    String? suggestedMarketplaceCategoryId,
    required String suggestedNameEn,
    required String suggestedNameUr,
    required String suggestedUnitType,
    String? notes,
  }) async {
    _isBusy = true;
    _errorMessage = null;
    _errorCode = null;
    notifyListeners();

    try {
      await _apiClient.createGlobalProductSuggestion(
        sourceListingId: sourceListingId,
        suggestedMarketplaceCategoryId: suggestedMarketplaceCategoryId,
        suggestedNameEn: suggestedNameEn,
        suggestedNameUr: suggestedNameUr,
        suggestedUnitType: suggestedUnitType,
        notes: notes,
      );
      return true;
    } catch (err) {
      _captureError(err);
      return false;
    } finally {
      _isBusy = false;
      notifyListeners();
    }
  }

  Future<SellerListingCreateResult?> createListing({
    required String sellerCategoryId,
    String? globalProductId,
    String? marketplaceCategoryId,
    required String titleEn,
    required String titleUr,
    required double pricePkr,
    required String unitType,
    String? customUnitLabel,
    required String stockMode,
    double? stockQty,
    bool sellerIsAvailable = true,
  }) async {
    _isBusy = true;
    _errorMessage = null;
    _errorCode = null;
    notifyListeners();

    try {
      final result = await _apiClient.createSellerListing(
        sellerCategoryId: sellerCategoryId,
        globalProductId: globalProductId,
        marketplaceCategoryId: marketplaceCategoryId,
        titleEn: titleEn,
        titleUr: titleUr,
        pricePkr: pricePkr,
        unitType: unitType,
        customUnitLabel: customUnitLabel,
        stockMode: stockMode,
        stockQty: stockQty,
        sellerIsAvailable: sellerIsAvailable,
      );
      _listings = await _apiClient.getSellerListings();
      return result;
    } catch (err) {
      _captureError(err);
      return null;
    } finally {
      _isBusy = false;
      notifyListeners();
    }
  }

  Future<SellerListing?> updateListing(
    String listingId, {
    String? sellerCategoryId,
    String? titleEn,
    String? titleUr,
    double? pricePkr,
    String? unitType,
    String? customUnitLabel,
    String? stockMode,
    double? stockQty,
    bool? sellerIsAvailable,
  }) async {
    _isBusy = true;
    _errorMessage = null;
    _errorCode = null;
    notifyListeners();

    try {
      final updated = await _apiClient.patchSellerListing(
        listingId,
        sellerCategoryId: sellerCategoryId,
        titleEn: titleEn,
        titleUr: titleUr,
        pricePkr: pricePkr,
        unitType: unitType,
        customUnitLabel: customUnitLabel,
        stockMode: stockMode,
        stockQty: stockQty,
        sellerIsAvailable: sellerIsAvailable,
      );
      _listings = _listings
          .map((item) => item.id == listingId ? updated : item)
          .toList();
      return updated;
    } catch (err) {
      _captureError(err);
      return null;
    } finally {
      _isBusy = false;
      notifyListeners();
    }
  }

  Future<bool> deleteListing(String listingId) async {
    _isBusy = true;
    _errorMessage = null;
    _errorCode = null;
    notifyListeners();

    try {
      await _apiClient.deleteSellerListing(listingId);
      _listings = _listings.where((item) => item.id != listingId).toList();
      return true;
    } catch (err) {
      _captureError(err);
      return false;
    } finally {
      _isBusy = false;
      notifyListeners();
    }
  }

  Future<SellerListing?> acknowledgeGlobalVersion(
    String listingId, {
    bool applyTitleEn = true,
    bool applyTitleUr = true,
    bool applyDefaultUnit = true,
    bool applyReferenceImage = false,
  }) async {
    _isBusy = true;
    _errorMessage = null;
    _errorCode = null;
    notifyListeners();

    try {
      final updated = await _apiClient.acknowledgeGlobalVersion(
        listingId,
        applyTitleEn: applyTitleEn,
        applyTitleUr: applyTitleUr,
        applyDefaultUnit: applyDefaultUnit,
        applyReferenceImage: applyReferenceImage,
      );
      _listings = _listings
          .map((item) => item.id == listingId ? updated : item)
          .toList();
      return updated;
    } catch (err) {
      _captureError(err);
      return null;
    } finally {
      _isBusy = false;
      notifyListeners();
    }
  }

  // ---------------------------------------------------------------------------
  // Seller Orders & Fulfilment
  // ---------------------------------------------------------------------------

  Future<void> loadOrders(SellerOrderTab tab, {bool silent = false}) async {
    final existing = _ordersByTab[tab];
    if (existing == null || existing.isEmpty) {
      final cached = await _cacheService.loadSellerOrders(tab);
      if (cached != null && cached.isNotEmpty) {
        _ordersByTab[tab] = cached;
        notifyListeners();
      }
    }

    final hasData = (_ordersByTab[tab] ?? const []).isNotEmpty;
    if (!silent && !hasData) {
      _isLoadingOrders = true;
      _errorMessage = null;
      _errorCode = null;
      notifyListeners();
    } else if (!silent) {
      _errorMessage = null;
      _errorCode = null;
    }

    try {
      final items = await _apiClient.getSellerOrders(tab: tab);
      _ordersByTab[tab] = items;
      await _cacheService.saveSellerOrders(tab, items);
    } catch (err) {
      if (!silent) {
        _captureError(err);
      }
    } finally {
      _isLoadingOrders = false;
      notifyListeners();
    }
  }

  Future<void> loadOrderDetail(String orderId) async {
    _isLoadingOrderDetail = true;
    _errorMessage = null;
    _errorCode = null;
    notifyListeners();

    try {
      _selectedOrder = await _apiClient.getSellerOrderDetail(orderId);
    } catch (err) {
      _captureError(err);
    } finally {
      _isLoadingOrderDetail = false;
      notifyListeners();
    }
  }

  Future<SellerOrderDetail?> _runOrderAction(
    Future<SellerOrderDetail> Function() action,
  ) async {
    _isBusy = true;
    _errorMessage = null;
    _errorCode = null;
    notifyListeners();

    try {
      final updated = await action();
      _selectedOrder = updated;
      return updated;
    } catch (err) {
      _captureError(err);
      return null;
    } finally {
      _isBusy = false;
      notifyListeners();
    }
  }

  Future<SellerOrderDetail?> acceptOrder(String orderId, {int? etaMinutes}) =>
      _runOrderAction(
        () => _apiClient.acceptSellerOrder(orderId, etaMinutes: etaMinutes),
      );

  Future<SellerOrderDetail?> rejectOrder(
    String orderId, {
    required String reason,
  }) =>
      _runOrderAction(
        () => _apiClient.rejectSellerOrder(orderId, reason: reason),
      );

  Future<SellerOrderDetail?> startPreparing(String orderId) =>
      _runOrderAction(() => _apiClient.startPreparingSellerOrder(orderId));

  Future<SellerOrderDetail?> readyForPickup(String orderId) =>
      _runOrderAction(() => _apiClient.readyForPickupSellerOrder(orderId));

  Future<SellerOrderDetail?> dispatchOrder(
    String orderId, {
    int? revisedEtaMinutes,
  }) =>
      _runOrderAction(
        () => _apiClient.dispatchSellerOrder(
          orderId,
          revisedEtaMinutes: revisedEtaMinutes,
        ),
      );

  Future<SellerOrderDetail?> respondPrepCancel(
    String orderId, {
    required String decision,
    String? note,
  }) =>
      _runOrderAction(
        () => _apiClient.respondPrepCancelSellerOrder(
          orderId,
          decision: decision,
          note: note,
        ),
      );

  Future<SellerOrderDetail?> emergencyCancel(
    String orderId, {
    required String reasonCode,
    required String note,
  }) =>
      _runOrderAction(
        () => _apiClient.emergencyCancelSellerOrder(
          orderId,
          reasonCode: reasonCode,
          note: note,
        ),
      );

  Future<SellerOrderDetail?> submitUnavailableItems(
    String orderId, {
    required List<Map<String, dynamic>> unavailableItems,
    bool acceptRemainingIfPlaced = false,
    int? etaMinutes,
    String? reasonNote,
  }) =>
      _runOrderAction(
        () => _apiClient.submitUnavailableItems(
          orderId,
          unavailableItems: unavailableItems,
          acceptRemainingIfPlaced: acceptRemainingIfPlaced,
          etaMinutes: etaMinutes,
          reasonNote: reasonNote,
        ),
      );

  Future<SellerOrderDetail?> handoverOrder(
    String orderId, {
    required bool cashReceived,
    required double collectedCashPkr,
    String? discrepancyNote,
  }) =>
      _runOrderAction(
        () => _apiClient.handoverSellerOrder(
          orderId,
          cashReceived: cashReceived,
          collectedCashPkr: collectedCashPkr,
          discrepancyNote: discrepancyNote,
        ),
      );

  Future<SellerOrderDetail?> failedHandoverOrder(
    String orderId, {
    required String reason,
    required String note,
    String? evidenceImagePath,
    required bool restoreStock,
  }) =>
      _runOrderAction(
        () => _apiClient.failedHandoverSellerOrder(
          orderId,
          reason: reason,
          note: note,
          evidenceImagePath: evidenceImagePath,
          restoreStock: restoreStock,
        ),
      );
}
