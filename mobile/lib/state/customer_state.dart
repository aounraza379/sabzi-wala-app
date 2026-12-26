import 'dart:async';

import 'package:flutter/material.dart';

import '../core/api_client.dart';
import '../core/api_error.dart';
import '../models/address.dart';
import '../models/cart.dart';
import '../models/discovery.dart';
import '../models/order.dart';
import '../services/local_cache_service.dart';

/// Manages customer & guest discovery, cart, checkout, addresses, and orders.
class CustomerState extends ChangeNotifier {
  CustomerState({
    required this._apiClient,
    this._isAuthenticated = false,
    LocalCacheService? cacheService,
    this.cartDebounceDuration = const Duration(milliseconds: 400),
  }) : _cacheService = cacheService ?? const LocalCacheService();

  final ApiClient _apiClient;
  final LocalCacheService _cacheService;
  final Duration cartDebounceDuration;
  bool _isAuthenticated;

  final Map<String, Timer> _cartDebounceTimers = {};
  final Map<String, int> _cartOpSeq = {};
  final Map<String, _PendingCartSync> _pendingCartSyncs = {};
  final Map<String, Future<bool>> _inFlightCartSyncs = {};

  // Location & fulfilment
  List<City> _cities = const [];
  List<Area> _areas = const [];
  City? _selectedCity;
  Area? _selectedArea;
  double _lat = 31.4504;
  double _lng = 73.1350;
  String _fulfilmentType = 'DELIVERY';
  bool _cityWide = false;
  SnappedLocation? _lastSnap;

  // Discovery
  bool _discoveryInitialized = false;
  bool _isLoadingShops = false;
  bool _isSearching = false;
  List<ShopSummary> _shops = const [];
  String _searchQuery = '';
  DiscoverySearchResult? _searchResult;

  // Cart
  bool _isLoadingCart = false;
  Cart? _serverCart;
  final List<GuestCartItem> _guestItems = [];
  CartConflict? _pendingConflict;
  CartMergeResponse? _lastMergeResult;

  // Addresses & checkout
  List<SavedAddress> _addresses = const [];
  String? _selectedAddressId;
  bool _isSubmittingOrder = false;

  // Orders
  bool _isLoadingOrders = false;
  List<OrderSummary> _activeOrders = const [];
  List<OrderSummary> _historyOrders = const [];
  OrderDetail? _selectedOrder;

  String? _errorMessage;

  // Getters
  bool get isAuthenticated => _isAuthenticated;
  List<City> get cities => _cities;
  List<Area> get areas => _areas;
  City? get selectedCity => _selectedCity;
  Area? get selectedArea => _selectedArea;
  double get lat => _lat;
  double get lng => _lng;
  String get fulfilmentType => _fulfilmentType;
  bool get cityWide => _cityWide;
  SnappedLocation? get lastSnap => _lastSnap;

  bool get discoveryInitialized => _discoveryInitialized;
  bool get isLoadingShops => _isLoadingShops;
  bool get isSearching => _isSearching;
  List<ShopSummary> get shops => _shops;
  String get searchQuery => _searchQuery;
  DiscoverySearchResult? get searchResult => _searchResult;

  bool get isLoadingCart => _isLoadingCart;
  Cart? get serverCart => _serverCart;
  List<GuestCartItem> get guestItems => List.unmodifiable(_guestItems);
  CartConflict? get pendingConflict => _pendingConflict;
  CartMergeResponse? get lastMergeResult => _lastMergeResult;

  int get cartBadgeCount =>
      _isAuthenticated ? (_serverCart?.items.length ?? 0) : _guestItems.length;

  double quantityInCart(String listingId) {
    if (!_isAuthenticated) {
      for (final item in _guestItems) {
        if (item.listingId == listingId) return item.quantity;
      }
      return 0;
    }
    final items = _serverCart?.items ?? const <CartItem>[];
    for (final item in items) {
      if (item.listingId == listingId) return item.quantity;
    }
    return 0;
  }

  double get guestSubtotalPkr =>
      _guestItems.fold(0.0, (sum, item) => sum + item.lineTotalPkr);

  List<SavedAddress> get addresses => _addresses;
  String? get selectedAddressId => _selectedAddressId;
  bool get isSubmittingOrder => _isSubmittingOrder;

  bool get isLoadingOrders => _isLoadingOrders;
  List<OrderSummary> get activeOrders => _activeOrders;
  List<OrderSummary> get historyOrders => _historyOrders;
  OrderDetail? get selectedOrder => _selectedOrder;
  String? get errorMessage => _errorMessage;

  void clearError() {
    if (_errorMessage != null) {
      _errorMessage = null;
      notifyListeners();
    }
  }

  void clearLastMergeResult() {
    _lastMergeResult = null;
    notifyListeners();
  }

  void setAuthenticated(bool value) {
    if (_isAuthenticated == value) return;
    _isAuthenticated = value;
    if (!value) {
      _cancelAllCartDebounceTimers(resetSequences: true);
      _serverCart = null;
      _addresses = const [];
      _selectedAddressId = null;
      _activeOrders = const [];
      _historyOrders = const [];
      _selectedOrder = null;
      _pendingConflict = null;
    }
    notifyListeners();
  }

  @override
  void dispose() {
    _cancelAllCartDebounceTimers(resetSequences: true);
    super.dispose();
  }

  void _cancelCartDebounceFor(String listingId, {bool completeWith = true}) {
    _cartDebounceTimers.remove(listingId)?.cancel();
    final pending = _pendingCartSyncs.remove(listingId);
    if (pending != null && !pending.completer.isCompleted) {
      pending.completer.complete(completeWith);
    }
  }

  void _cancelAllCartDebounceTimers({bool resetSequences = false}) {
    for (final timer in _cartDebounceTimers.values) {
      timer.cancel();
    }
    _cartDebounceTimers.clear();
    for (final pending in _pendingCartSyncs.values) {
      if (!pending.completer.isCompleted) {
        pending.completer.complete(false);
      }
    }
    _pendingCartSyncs.clear();
    if (resetSequences) {
      _cartOpSeq.clear();
    } else {
      for (final key in _cartOpSeq.keys.toList()) {
        _cartOpSeq[key] = (_cartOpSeq[key] ?? 0) + 1;
      }
    }
  }

  Future<bool> _scheduleDebouncedCartSync({
    required String listingId,
    required double quantity,
    required String fulfilmentType,
    required Cart? previousCart,
  }) {
    final seq = (_cartOpSeq[listingId] ?? 0) + 1;
    _cartOpSeq[listingId] = seq;

    final existingPending = _pendingCartSyncs.remove(listingId);
    final rollbackCart = existingPending?.rollbackCart ?? previousCart;
    _cartDebounceTimers.remove(listingId)?.cancel();
    if (existingPending != null && !existingPending.completer.isCompleted) {
      existingPending.completer.complete(true);
    }

    final completer = Completer<bool>();
    _pendingCartSyncs[listingId] = _PendingCartSync(
      listingId: listingId,
      quantity: quantity,
      seq: seq,
      fulfilmentType: fulfilmentType,
      rollbackCart: rollbackCart,
      completer: completer,
    );

    _cartDebounceTimers[listingId] = Timer(
      cartDebounceDuration,
      () => unawaited(_executePendingCartSync(listingId)),
    );

    return completer.future;
  }

  Future<bool> _executePendingCartSync(String listingId) async {
    _cartDebounceTimers.remove(listingId)?.cancel();
    final pending = _pendingCartSyncs.remove(listingId);
    if (pending == null) return true;
    if (!_isAuthenticated) {
      if (!pending.completer.isCompleted) {
        pending.completer.complete(false);
      }
      return false;
    }

    final future = _runDebouncedUpsert(pending);
    _inFlightCartSyncs[listingId] = future;
    final ok = await future;
    if (identical(_inFlightCartSyncs[listingId], future)) {
      _inFlightCartSyncs.remove(listingId);
    }
    if (!pending.completer.isCompleted) {
      pending.completer.complete(ok);
    }
    return ok;
  }

  Future<bool> _runDebouncedUpsert(_PendingCartSync pending) async {
    try {
      final updated = await _apiClient.upsertCartItem(
        listingId: pending.listingId,
        quantity: pending.quantity,
        fulfilmentType: pending.fulfilmentType,
      );
      if (!_isAuthenticated || _cartOpSeq[pending.listingId] != pending.seq) {
        return true;
      }
      _serverCart = updated;
      _pendingConflict = null;
      notifyListeners();
      return true;
    } on ApiError catch (err) {
      if (!_isAuthenticated || _cartOpSeq[pending.listingId] != pending.seq) {
        return false;
      }
      _serverCart = pending.rollbackCart;
      _errorMessage = _mapApiError(err);
      notifyListeners();
      return false;
    } catch (_) {
      if (!_isAuthenticated || _cartOpSeq[pending.listingId] != pending.seq) {
        return false;
      }
      _serverCart = pending.rollbackCart;
      _errorMessage = 'Could not update cart. Please try again.';
      notifyListeners();
      return false;
    }
  }

  /// Flushes all pending debounced cart edits and awaits any in-flight syncs.
  Future<void> flushPendingCartUpdates() async {
    final pendingIds = _pendingCartSyncs.keys.toList(growable: false);
    if (pendingIds.isNotEmpty) {
      await Future.wait(pendingIds.map(_executePendingCartSync));
    }
    final inFlight = _inFlightCartSyncs.values.toList(growable: false);
    if (inFlight.isNotEmpty) {
      await Future.wait(inFlight);
    }
  }

  String _mapApiError(ApiError err) {
    final msg = err.friendlyMessage;
    switch (err.statusCode) {
      case 401:
        return 'Session expired. Please sign in again.';
      case 403:
        return msg.isNotEmpty
            ? msg
            : 'You do not have permission for this action.';
      case 409:
        return msg.isNotEmpty
            ? msg
            : 'Action conflicts with current state.';
      case 422:
        return msg.isNotEmpty
            ? msg
            : 'Please check your input values.';
      default:
        return msg;
    }
  }

  // ---------------------------------------------------------------------------
  // Discovery & Location
  // ---------------------------------------------------------------------------

  Future<void> initDiscovery() async {
    if (_discoveryInitialized && _cities.isNotEmpty) return;
    _discoveryInitialized = true;
    _errorMessage = null;

    // Stale-while-revalidate: hydrate from local cache immediately so returning
    // users see cached cities/areas/shops without a blocking loading spinner.
    var hydratedShops = false;
    final cachedCities = await _cacheService.loadCities();
    if (cachedCities != null && cachedCities.isNotEmpty) {
      _cities = cachedCities;
      _selectedCity = _cities.first;
      _lat = _selectedCity!.centerLat;
      _lng = _selectedCity!.centerLng;
      final cachedAreas = await _cacheService.loadAreas(_selectedCity!.id);
      if (cachedAreas != null && cachedAreas.isNotEmpty) {
        _areas = cachedAreas;
        _selectedArea = _areas.first;
        _lat = _selectedArea!.centroidLat;
        _lng = _selectedArea!.centroidLng;
      }
      final isDelivery = _fulfilmentType == 'DELIVERY';
      final cachedAreaId = isDelivery
          ? (_selectedArea?.id ?? (_areas.isNotEmpty ? _areas.first.id : null))
          : _selectedArea?.id;
      final cachedShops = await _cacheService.loadShops(
        cityId: _selectedCity!.id,
        areaId: cachedAreaId,
        fulfilmentType: _fulfilmentType,
        cityWide: isDelivery ? false : _cityWide,
      );
      if (cachedShops != null && cachedShops.isNotEmpty) {
        _shops = cachedShops;
        hydratedShops = true;
      }
    }

    _isLoadingShops = !hydratedShops;
    notifyListeners();

    try {
      final freshCities = await _apiClient.getCities();
      _cities = freshCities;
      if (freshCities.isNotEmpty) {
        await _cacheService.saveCities(freshCities);
        _selectedCity = freshCities.first;
        _lat = _selectedCity!.centerLat;
        _lng = _selectedCity!.centerLng;
        final freshAreas = await _apiClient.getCityAreas(_selectedCity!.id);
        _areas = freshAreas;
        if (freshAreas.isNotEmpty) {
          await _cacheService.saveAreas(_selectedCity!.id, freshAreas);
          _selectedArea = freshAreas.first;
          _lat = _selectedArea!.centroidLat;
          _lng = _selectedArea!.centroidLng;
        }
        await _fetchShopsInternal();
      }
    } on ApiError catch (err) {
      _errorMessage = _mapApiError(err);
    } catch (_) {
      // Ignore network/mock errors on initial silent bootstrap.
    } finally {
      _isLoadingShops = false;
      notifyListeners();
    }
  }

  Future<void> selectCity(City city) async {
    _selectedCity = city;
    _selectedArea = null;
    _areas = const [];
    _lat = city.centerLat;
    _lng = city.centerLng;
    _lastSnap = null;
    _errorMessage = null;
    _isLoadingShops = true;
    notifyListeners();

    try {
      _areas = await _apiClient.getCityAreas(city.id);
      if (_areas.isNotEmpty) {
        await _cacheService.saveAreas(city.id, _areas);
        _selectedArea = _areas.first;
        _lat = _selectedArea!.centroidLat;
        _lng = _selectedArea!.centroidLng;
      }
      await _fetchShopsOrSearch();
    } on ApiError catch (err) {
      _errorMessage = _mapApiError(err);
    } finally {
      _isLoadingShops = false;
      notifyListeners();
    }
  }

  Future<void> selectArea(Area? area) async {
    if (area == null && _fulfilmentType == 'DELIVERY') {
      if (_areas.isNotEmpty) {
        _selectedArea = _areas.first;
        _lat = _selectedArea!.centroidLat;
        _lng = _selectedArea!.centroidLng;
      }
      _lastSnap = null;
      await refreshDiscovery();
      return;
    }
    _selectedArea = area;
    _lastSnap = null;
    if (area != null) {
      _lat = area.centroidLat;
      _lng = area.centroidLng;
    } else if (_selectedCity != null) {
      _lat = _selectedCity!.centerLat;
      _lng = _selectedCity!.centerLng;
    }
    await refreshDiscovery();
  }

  Future<SnappedLocation?> snapManualLocation(double lat, double lng) async {
    _errorMessage = null;
    _isLoadingShops = true;
    notifyListeners();

    try {
      final snap = await _apiClient.snapLocation(
        lat: lat,
        lng: lng,
        cityId: _selectedCity?.id,
      );
      _lastSnap = snap;
      _lat = lat;
      _lng = lng;
      if (snap.snapped && snap.area != null) {
        _selectedArea = snap.area;
      }
      await _fetchShopsOrSearch();
      return snap;
    } on ApiError catch (err) {
      _errorMessage = _mapApiError(err);
      return null;
    } finally {
      _isLoadingShops = false;
      notifyListeners();
    }
  }

  Future<void> setFulfilmentType(String type) async {
    if (_fulfilmentType == type) return;
    _fulfilmentType = type;
    if (type == 'DELIVERY') {
      _cityWide = false;
      if (_selectedArea == null && _areas.isNotEmpty) {
        _selectedArea = _areas.first;
        _lat = _selectedArea!.centroidLat;
        _lng = _selectedArea!.centroidLng;
      }
    }
    await refreshDiscovery();
  }

  /// Switch active checkout & cart fulfilment to `PICKUP` (e.g. for PICKUP_ONLY buyers).
  Future<void> switchCheckoutToPickup() async {
    _fulfilmentType = 'PICKUP';
    final currentCart = _serverCart;
    if (currentCart != null && currentCart.fulfilmentType != 'PICKUP') {
      final newTotal = currentCart.itemsSubtotalPkr + currentCart.platformFeePkr;
      _serverCart = Cart(
        cartId: currentCart.cartId,
        seller: currentCart.seller,
        fulfilmentType: 'PICKUP',
        items: currentCart.items,
        itemsSubtotalPkr: currentCart.itemsSubtotalPkr,
        deliveryFeePkr: null,
        platformFeePkr: currentCart.platformFeePkr,
        estimatedTotalPkr: newTotal,
        minOrderAmountPkr: currentCart.minOrderAmountPkr,
        meetsMinOrder: currentCart.meetsMinOrder,
        hasUnavailableItems: currentCart.hasUnavailableItems,
        deliveryEligibility: currentCart.deliveryEligibility,
      );
    }
    notifyListeners();

    if (_isAuthenticated && currentCart != null && currentCart.items.isNotEmpty) {
      try {
        final firstItem = currentCart.items.first;
        _serverCart = await _apiClient.upsertCartItem(
          listingId: firstItem.listingId,
          quantity: firstItem.quantity,
          fulfilmentType: 'PICKUP',
        );
        notifyListeners();
      } catch (_) {
        // Keep optimistic PICKUP cart state if background sync fails.
      }
    }
  }

  Future<void> setCityWide(bool value) async {
    final effective = _fulfilmentType == 'DELIVERY' ? false : value;
    if (_cityWide == effective) return;
    _cityWide = effective;
    await refreshDiscovery();
  }

  Future<void> refreshDiscovery() async {
    if (_selectedCity == null) return;
    _isLoadingShops = true;
    _errorMessage = null;
    notifyListeners();
    try {
      await _fetchShopsOrSearch();
    } on ApiError catch (err) {
      _errorMessage = _mapApiError(err);
    } finally {
      _isLoadingShops = false;
      notifyListeners();
    }
  }

  Future<void> _fetchShopsOrSearch() async {
    if (_searchQuery.trim().isNotEmpty) {
      await _fetchSearchInternal(_searchQuery.trim());
    } else {
      await _fetchShopsInternal();
    }
  }

  Future<void> _fetchShopsInternal() async {
    final city = _selectedCity;
    if (city == null) return;
    final isDelivery = _fulfilmentType == 'DELIVERY';
    final effectiveAreaId = isDelivery
        ? (_selectedArea?.id ?? (_areas.isNotEmpty ? _areas.first.id : null))
        : _selectedArea?.id;
    if (isDelivery && effectiveAreaId == null) {
      _shops = const [];
      return;
    }
    final effectiveCityWide = isDelivery ? false : _cityWide;
    _shops = await _apiClient.getDiscoveryShops(
      cityId: city.id,
      fulfilmentType: _fulfilmentType,
      areaId: effectiveAreaId,
      lat: _lat,
      lng: _lng,
      cityWide: effectiveCityWide,
    );
    await _cacheService.saveShops(
      cityId: city.id,
      areaId: effectiveAreaId,
      fulfilmentType: _fulfilmentType,
      cityWide: effectiveCityWide,
      shops: _shops,
    );
  }

  Future<void> search(String query) async {
    final trimmed = query.trim();
    _searchQuery = trimmed;
    if (trimmed.isEmpty) {
      _searchResult = null;
      await refreshDiscovery();
      return;
    }
    if (_selectedCity == null) return;

    _isSearching = true;
    _errorMessage = null;
    notifyListeners();

    try {
      await _fetchSearchInternal(trimmed);
    } on ApiError catch (err) {
      _errorMessage = _mapApiError(err);
    } finally {
      _isSearching = false;
      notifyListeners();
    }
  }

  Future<void> _fetchSearchInternal(String trimmed) async {
    final city = _selectedCity;
    if (city == null) return;
    final isDelivery = _fulfilmentType == 'DELIVERY';
    final effectiveAreaId = isDelivery
        ? (_selectedArea?.id ?? (_areas.isNotEmpty ? _areas.first.id : null))
        : _selectedArea?.id;
    if (isDelivery && effectiveAreaId == null) {
      _searchResult = null;
      return;
    }
    _searchResult = await _apiClient.searchDiscovery(
      query: trimmed,
      cityId: city.id,
      fulfilmentType: _fulfilmentType,
      areaId: effectiveAreaId,
      lat: _lat,
      lng: _lng,
      cityWide: isDelivery ? false : _cityWide,
    );
  }

  void clearSearch() {
    _searchQuery = '';
    _searchResult = null;
    refreshDiscovery();
  }

  // ---------------------------------------------------------------------------
  // Cart (Guest + Authenticated)
  // ---------------------------------------------------------------------------

  Future<void> loadCart({String? addressId, bool silent = false}) async {
    if (!_isAuthenticated) return;
    if (!silent && _serverCart == null) {
      _isLoadingCart = true;
      _errorMessage = null;
      notifyListeners();
    } else if (!silent) {
      _errorMessage = null;
    }
    try {
      _serverCart = await _apiClient.getCart(
        addressId: addressId ?? _selectedAddressId,
      );
    } on ApiError catch (err) {
      if (!silent) {
        _errorMessage = _mapApiError(err);
      }
    } catch (_) {
      // Ignore transient errors on silent background preload.
    } finally {
      _isLoadingCart = false;
      notifyListeners();
    }
  }

  Future<bool> addToCart({
    required ListingItem listing,
    required double quantity,
    String? shopNameEn,
    String? shopNameUr,
    bool confirmSellerSwitch = false,
  }) async {
    _errorMessage = null;

    if (!_isAuthenticated) {
      if (_guestItems.isNotEmpty &&
          _guestItems.first.sellerId != listing.sellerId) {
        if (!confirmSellerSwitch) {
          _pendingConflict = CartConflict(
            listingId: listing.id,
            quantity: quantity,
            fulfilmentType: _fulfilmentType,
            message:
                'Your cart contains items from ${_guestItems.first.shopNameEn}. Switch seller?',
            existingSellerName: _guestItems.first.shopNameEn,
          );
          notifyListeners();
          return false;
        }
        _guestItems.clear();
      }

      final idx = _guestItems.indexWhere((i) => i.listingId == listing.id);
      if (idx >= 0) {
        _guestItems[idx] = _guestItems[idx].copyWith(
          quantity: _guestItems[idx].quantity + quantity,
        );
      } else {
        _guestItems.add(
          GuestCartItem(
            listingId: listing.id,
            sellerId: listing.sellerId,
            shopNameEn: shopNameEn ?? listing.shopNameEn ?? 'Shop',
            shopNameUr: shopNameUr ?? listing.shopNameUr ?? 'دکان',
            titleEn: listing.titleEn,
            titleUr: listing.titleUr,
            unitType: listing.unitType,
            customUnitLabel: listing.customUnitLabel,
            unitPricePkr: listing.pricePkr,
            quantity: quantity,
            stockMode: listing.stockMode,
            stockQty: listing.stockQty,
          ),
        );
      }
      _pendingConflict = null;
      notifyListeners();
      return true;
    }

    final previousCart = _serverCart;
    final isSameSeller = previousCart != null &&
        previousCart.seller != null &&
        previousCart.seller!.id == listing.sellerId;

    if (isSameSeller) {
      final nextItems = List<CartItem>.from(previousCart.items);
      final idx = nextItems.indexWhere((i) => i.listingId == listing.id);
      if (idx >= 0) {
        nextItems[idx] = nextItems[idx].copyWith(quantity: quantity);
      } else {
        nextItems.add(
          CartItem(
            listingId: listing.id,
            titleEn: listing.titleEn,
            titleUr: listing.titleUr,
            unitType: listing.unitType,
            customUnitLabel: listing.customUnitLabel,
            imagePath: listing.imagePath,
            unitPricePkr: listing.pricePkr,
            quantity: quantity,
            lineTotalPkr: listing.pricePkr * quantity,
            stockMode: listing.stockMode,
            stockQty: listing.stockQty,
            effectiveIsAvailable: listing.effectiveIsAvailable,
            isQuantityAvailable: true,
          ),
        );
      }
      _serverCart = _recalculateOptimisticCart(previousCart, nextItems);
      _pendingConflict = null;
      notifyListeners();
      return _scheduleDebouncedCartSync(
        listingId: listing.id,
        quantity: quantity,
        fulfilmentType: previousCart.fulfilmentType ?? _fulfilmentType,
        previousCart: previousCart,
      );
    } else {
      _isLoadingCart = true;
      notifyListeners();
    }

    try {
      _serverCart = await _apiClient.upsertCartItem(
        listingId: listing.id,
        quantity: quantity,
        confirmSellerSwitch: confirmSellerSwitch,
        fulfilmentType: _fulfilmentType,
      );
      _pendingConflict = null;
      return true;
    } on ApiError catch (err) {
      _serverCart = previousCart;
      if (err.statusCode == 409 && err.code == 'CART_SELLER_CONFLICT') {
        _pendingConflict = CartConflict(
          listingId: listing.id,
          quantity: quantity,
          fulfilmentType: _fulfilmentType,
          message: err.message,
          existingSellerName: _serverCart?.seller?.shopNameEn,
        );
      } else {
        _errorMessage = _mapApiError(err);
      }
      return false;
    } catch (_) {
      _serverCart = previousCart;
      _errorMessage = 'Could not update cart. Please try again.';
      return false;
    } finally {
      _isLoadingCart = false;
      notifyListeners();
    }
  }

  Cart _recalculateOptimisticCart(Cart base, List<CartItem> nextItems) {
    if (nextItems.isEmpty) {
      return const Cart();
    }
    final subtotal = nextItems.fold(0.0, (sum, i) => sum + i.lineTotalPkr);
    final deliveryFee = base.deliveryFeePkr ?? 0.0;
    final estimatedTotal = subtotal + deliveryFee + base.platformFeePkr;
    final meetsMin =
        base.minOrderAmountPkr == null || subtotal >= base.minOrderAmountPkr!;
    final hasUnavailable = nextItems.any(
      (i) => !i.effectiveIsAvailable || !i.isQuantityAvailable,
    );
    return base.copyWith(
      items: nextItems,
      itemsSubtotalPkr: subtotal,
      estimatedTotalPkr: estimatedTotal,
      meetsMinOrder: meetsMin,
      hasUnavailableItems: hasUnavailable,
    );
  }

  Future<bool> resolveConflictAndSwitch() async {
    final conflict = _pendingConflict;
    if (conflict == null) return false;

    if (!_isAuthenticated) {
      // Guest cart switch handled by caller re-invoking or clearing
      _guestItems.clear();
      _pendingConflict = null;
      notifyListeners();
      return true;
    }

    _isLoadingCart = true;
    _errorMessage = null;
    notifyListeners();
    try {
      _serverCart = await _apiClient.upsertCartItem(
        listingId: conflict.listingId,
        quantity: conflict.quantity,
        confirmSellerSwitch: true,
        fulfilmentType: conflict.fulfilmentType ?? _fulfilmentType,
      );
      _pendingConflict = null;
      return true;
    } on ApiError catch (err) {
      _errorMessage = _mapApiError(err);
      return false;
    } finally {
      _isLoadingCart = false;
      notifyListeners();
    }
  }

  void dismissConflict() {
    if (_pendingConflict != null) {
      _pendingConflict = null;
      notifyListeners();
    }
  }

  Future<void> updateCartItemQuantity(String listingId, double quantity) async {
    if (quantity <= 0) {
      await removeCartItem(listingId);
      return;
    }
    if (!_isAuthenticated) {
      final idx = _guestItems.indexWhere((i) => i.listingId == listingId);
      if (idx >= 0) {
        _guestItems[idx] = _guestItems[idx].copyWith(quantity: quantity);
        notifyListeners();
      }
      return;
    }

    final previousCart = _serverCart;
    _errorMessage = null;
    if (previousCart != null) {
      final nextItems = previousCart.items
          .map(
            (i) => i.listingId == listingId ? i.copyWith(quantity: quantity) : i,
          )
          .toList();
      _serverCart = _recalculateOptimisticCart(previousCart, nextItems);
      notifyListeners();
    }
    await _scheduleDebouncedCartSync(
      listingId: listingId,
      quantity: quantity,
      fulfilmentType: previousCart?.fulfilmentType ?? _fulfilmentType,
      previousCart: previousCart,
    );
  }

  Future<void> removeCartItem(String listingId) async {
    _cancelCartDebounceFor(listingId);
    if (!_isAuthenticated) {
      _guestItems.removeWhere((i) => i.listingId == listingId);
      notifyListeners();
      return;
    }

    final seq = (_cartOpSeq[listingId] ?? 0) + 1;
    _cartOpSeq[listingId] = seq;
    final previousCart = _serverCart;
    _errorMessage = null;
    if (previousCart != null) {
      final nextItems =
          previousCart.items.where((i) => i.listingId != listingId).toList();
      _serverCart = _recalculateOptimisticCart(previousCart, nextItems);
      notifyListeners();
    }
    try {
      final updated = await _apiClient.removeCartItem(listingId);
      if (_isAuthenticated && _cartOpSeq[listingId] == seq) {
        _serverCart = updated;
      }
    } on ApiError catch (err) {
      if (_isAuthenticated && _cartOpSeq[listingId] == seq) {
        _serverCart = previousCart;
        _errorMessage = _mapApiError(err);
      }
    } catch (_) {
      if (_isAuthenticated && _cartOpSeq[listingId] == seq) {
        _serverCart = previousCart;
        _errorMessage = 'Could not update cart. Please try again.';
      }
    } finally {
      notifyListeners();
    }
  }

  Future<void> clearCart() async {
    _cancelAllCartDebounceTimers();
    if (!_isAuthenticated) {
      _guestItems.clear();
      notifyListeners();
      return;
    }

    _isLoadingCart = true;
    _errorMessage = null;
    notifyListeners();
    try {
      _serverCart = await _apiClient.clearCart();
    } on ApiError catch (err) {
      _errorMessage = _mapApiError(err);
    } finally {
      _isLoadingCart = false;
      notifyListeners();
    }
  }

  Future<void> mergeGuestCartOnSignIn({bool confirmSellerSwitch = true}) async {
    if (!_isAuthenticated) return;
    if (_guestItems.isEmpty) {
      await loadCart();
      return;
    }

    _isLoadingCart = true;
    _errorMessage = null;
    notifyListeners();

    try {
      final mergeItems = _guestItems
          .map(
            (i) => <String, dynamic>{
              'listing_id': i.listingId,
              'quantity': i.quantity.toStringAsFixed(3),
            },
          )
          .toList();
      final res = await _apiClient.mergeCart(
        items: mergeItems,
        confirmSellerSwitch: confirmSellerSwitch,
        fulfilmentType: _fulfilmentType,
      );
      _serverCart = res.cart;
      _lastMergeResult = res;
      _guestItems.clear();
    } on ApiError catch (err) {
      _errorMessage = _mapApiError(err);
    } finally {
      _isLoadingCart = false;
      notifyListeners();
    }
  }

  // ---------------------------------------------------------------------------
  // Addresses & Checkout
  // ---------------------------------------------------------------------------

  Future<void> loadAddresses() async {
    if (!_isAuthenticated) return;
    try {
      _addresses = await _apiClient.getAddresses();
      if (_selectedAddressId == null && _addresses.isNotEmpty) {
        final def = _addresses.where((a) => a.isDefault).toList();
        _selectedAddressId = def.isNotEmpty ? def.first.id : _addresses.first.id;
      }
      notifyListeners();
    } on ApiError catch (err) {
      _errorMessage = _mapApiError(err);
      notifyListeners();
    }
  }

  void selectAddress(String addressId) {
    _selectedAddressId = addressId;
    notifyListeners();
    loadCart(addressId: addressId);
  }

  Future<SavedAddress?> createAddress({
    required String cityId,
    required String areaId,
    required String label,
    required String streetAddress,
    String? landmark,
    required double lat,
    required double lng,
    bool isDefault = false,
  }) async {
    _errorMessage = null;
    try {
      final created = await _apiClient.createAddress(
        cityId: cityId,
        areaId: areaId,
        label: label,
        streetAddress: streetAddress,
        landmark: landmark,
        lat: lat,
        lng: lng,
        isDefault: isDefault,
      );
      _addresses = [created, ..._addresses];
      _selectedAddressId = created.id;
      notifyListeners();
      await loadCart(addressId: created.id);
      return created;
    } on ApiError catch (err) {
      _errorMessage = _mapApiError(err);
      notifyListeners();
      return null;
    }
  }

  Future<SavedAddress?> updateAddress(
    String addressId, {
    String? cityId,
    String? areaId,
    String? label,
    String? streetAddress,
    String? landmark,
    double? lat,
    double? lng,
    bool? isDefault,
  }) async {
    _errorMessage = null;
    try {
      final updated = await _apiClient.updateAddress(
        addressId,
        cityId: cityId,
        areaId: areaId,
        label: label,
        streetAddress: streetAddress,
        landmark: landmark,
        lat: lat,
        lng: lng,
        isDefault: isDefault,
      );
      _addresses = _addresses
          .map((a) => a.id == addressId ? updated : a)
          .toList();
      notifyListeners();
      if (_selectedAddressId == addressId) {
        await loadCart(addressId: addressId);
      }
      return updated;
    } on ApiError catch (err) {
      _errorMessage = _mapApiError(err);
      notifyListeners();
      return null;
    }
  }

  Future<bool> deleteAddress(String addressId) async {
    _errorMessage = null;
    try {
      await _apiClient.deleteAddress(addressId);
      _addresses = _addresses.where((a) => a.id != addressId).toList();
      if (_selectedAddressId == addressId) {
        final def = _addresses.where((a) => a.isDefault).toList();
        _selectedAddressId = def.isNotEmpty
            ? def.first.id
            : (_addresses.isNotEmpty ? _addresses.first.id : null);
      }
      notifyListeners();
      if (_isAuthenticated && _selectedAddressId != null) {
        await loadCart(addressId: _selectedAddressId);
      }
      return true;
    } on ApiError catch (err) {
      _errorMessage = _mapApiError(err);
      notifyListeners();
      return false;
    }
  }

  Future<OrderDetail?> placeOrder({
    required String contactPhone,
    required String unavailablePref,
    String? deliveryAddressId,
    required String idempotencyKey,
  }) async {
    await flushPendingCartUpdates();
    final cart = _serverCart;
    if (cart == null || cart.seller == null || cart.items.isEmpty) {
      return null;
    }

    _isSubmittingOrder = true;
    _errorMessage = null;
    notifyListeners();

    try {
      final fulfilment = cart.fulfilmentType ?? _fulfilmentType;
      final order = await _apiClient.createOrder(
        sellerId: cart.seller!.id,
        fulfilmentType: fulfilment,
        scheduleType: 'IMMEDIATE',
        deliveryAddressId:
            fulfilment == 'DELIVERY' ? (deliveryAddressId ?? _selectedAddressId) : null,
        contactPhone: contactPhone,
        unavailablePref: unavailablePref,
        items: cart.items
            .map(
              (item) => <String, dynamic>{
                'listing_id': item.listingId,
                'quantity': item.quantity.toStringAsFixed(3),
              },
            )
            .toList(),
        idempotencyKey: idempotencyKey,
      );
      _selectedOrder = order;
      _serverCart = const Cart();
      await loadOrders();
      return order;
    } on ApiError catch (err) {
      _errorMessage = _mapApiError(err);
      return null;
    } finally {
      _isSubmittingOrder = false;
      notifyListeners();
    }
  }

  // ---------------------------------------------------------------------------
  // Orders
  // ---------------------------------------------------------------------------

  Future<void> loadOrders({bool silent = false}) async {
    if (!_isAuthenticated) return;

    if (_activeOrders.isEmpty && _historyOrders.isEmpty) {
      final cached = await _cacheService.loadCustomerOrders();
      if (cached != null &&
          (cached.active.isNotEmpty || cached.history.isNotEmpty)) {
        _activeOrders = cached.active;
        _historyOrders = cached.history;
        notifyListeners();
      }
    }

    final hasData = _activeOrders.isNotEmpty || _historyOrders.isNotEmpty;
    if (!silent && !hasData) {
      _isLoadingOrders = true;
      _errorMessage = null;
      notifyListeners();
    } else if (!silent) {
      _errorMessage = null;
    }

    try {
      final results = await Future.wait([
        _apiClient.getOrders(statusGroup: 'active'),
        _apiClient.getOrders(statusGroup: 'history'),
      ]);
      _activeOrders = results[0];
      _historyOrders = results[1];
      await _cacheService.saveCustomerOrders(
        active: _activeOrders,
        history: _historyOrders,
      );
    } on ApiError catch (err) {
      if (!silent) {
        _errorMessage = _mapApiError(err);
      }
    } catch (_) {
      // Ignore transient errors during silent background refresh.
    } finally {
      _isLoadingOrders = false;
      notifyListeners();
    }
  }

  Future<OrderDetail?> loadOrderDetail(String orderId) async {
    if (!_isAuthenticated) return null;
    _errorMessage = null;
    try {
      final detail = await _apiClient.getOrderDetail(orderId);
      _selectedOrder = detail;
      notifyListeners();
      return detail;
    } on ApiError catch (err) {
      _errorMessage = _mapApiError(err);
      notifyListeners();
      return null;
    }
  }

  Future<OrderDetail?> cancelOrder(String orderId, {String? note}) async {
    _errorMessage = null;
    try {
      final detail = await _apiClient.cancelOrder(orderId, note: note);
      _selectedOrder = detail;
      notifyListeners();
      await loadOrders();
      return detail;
    } on ApiError catch (err) {
      _errorMessage = _mapApiError(err);
      notifyListeners();
      return null;
    }
  }

  Future<OrderDetail?> respondProposal(
    String orderId, {
    required String decision,
    String? note,
  }) async {
    _errorMessage = null;
    try {
      final detail = await _apiClient.respondUnavailableProposal(
        orderId,
        decision: decision,
        note: note,
      );
      _selectedOrder = detail;
      notifyListeners();
      await loadOrders();
      return detail;
    } on ApiError catch (err) {
      _errorMessage = _mapApiError(err);
      notifyListeners();
      return null;
    }
  }

  Future<OrderDetail?> confirmOrderReceived(String orderId) async {
    _errorMessage = null;
    try {
      final detail = await _apiClient.confirmOrderReceived(orderId);
      _selectedOrder = detail;
      notifyListeners();
      await loadOrders();
      return detail;
    } on ApiError catch (err) {
      _errorMessage = _mapApiError(err);
      notifyListeners();
      return null;
    }
  }
}

class _PendingCartSync {
  const _PendingCartSync({
    required this.listingId,
    required this.quantity,
    required this.seq,
    required this.fulfilmentType,
    required this.rollbackCart,
    required this.completer,
  });

  final String listingId;
  final double quantity;
  final int seq;
  final String fulfilmentType;
  final Cart? rollbackCart;
  final Completer<bool> completer;
}
