import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:sabzi_wala/core/api_client.dart';
import 'package:sabzi_wala/models/seller.dart';
import 'package:sabzi_wala/state/seller_state.dart';

http.Response _jsonResponse(Object body, [int status = 200]) {
  return http.Response.bytes(
    utf8.encode(jsonEncode(body)),
    status,
    headers: const {'content-type': 'application/json; charset=utf-8'},
  );
}

Map<String, dynamic> _sellerOrderDetailJson({
  required String id,
  required String status,
  String fulfilmentType = 'DELIVERY',
}) {
  return {
    'id': id,
    'order_number': 'SW-1001',
    'customer_id': 'cust-1',
    'customer_name': 'Bilal',
    'seller_id': 'seller-1',
    'city_id': 'city-1',
    'order_status': status,
    'payment_status': 'COD_PENDING',
    'delivery_status': 'PENDING',
    'fulfilment_type': fulfilmentType,
    'schedule_type': 'IMMEDIATE',
    'unavailable_pref': 'ASK_ME_FIRST',
    'phone_masked': false,
    'items_subtotal_pkr': '250.00',
    'delivery_fee_pkr': '50.00',
    'platform_fee_pkr': '0.00',
    'commission_rate_bps': 500,
    'commission_amount_pkr': '12.50',
    'total_cod_due_pkr': '300.00',
    'complaint_open': false,
    'created_at': '2026-12-17T10:00:00Z',
    'updated_at': '2026-12-17T10:00:00Z',
    'items': [
      {
        'id': 'item-1',
        'listing_id': 'listing-1',
        'snapshot_name_en': 'Tomatoes',
        'snapshot_name_ur': 'ٹماٹر',
        'snapshot_unit_type': 'kg',
        'snapshot_unit_price_pkr': '125.00',
        'original_quantity': '2.000',
        'original_line_total_pkr': '250.00',
        'active_quantity': '2.000',
        'active_line_total_pkr': '250.00',
        'line_status': 'ACTIVE',
      },
    ],
    'stock_movements': const [],
    'status_history': const [],
    'active_proposals': const [],
  };
}

void main() {
  group('SellerState', () {
    test('uploads verification doc via signed URL and submits onboarding',
        () async {
      final recorded = <http.Request>[];
      final uploadedUrls = <String>[];

      final apiClient = ApiClient(
        baseUrl: 'https://api.sabziwala.test',
        tokenProvider: () async => 'jwt-token',
        signedUrlUploader: (url, bytes, mimeType) async {
          uploadedUrls.add('$url|$mimeType|${bytes.length}');
        },
        httpClient: MockClient((request) async {
          recorded.add(request);
          if (request.url.path == '/api/v1/seller/onboarding/upload-url') {
            return http.Response(
              jsonEncode({
                'bucket': 'seller-docs',
                'storage_path': 'u1/cnic_front.jpg',
                'upload_url': 'https://storage.test/signed/cnic_front',
                'expires_in_seconds': 600,
              }),
              200,
            );
          }
          if (request.url.path == '/api/v1/seller/onboarding') {
            return http.Response(
              jsonEncode({
                'seller_id': 'seller-1',
                'user_id': 'user-1',
                'verification_status': 'PENDING_VERIFICATION',
              }),
              201,
            );
          }
          return http.Response('{}', 200);
        }),
      );

      final state = SellerState(apiClient: apiClient, isAuthenticated: true);
      final doc = await state.uploadVerificationDoc(
        docType: 'CNIC_FRONT',
        mimeType: 'image/jpeg',
        bytes: [1, 2, 3, 4],
      );

      expect(doc, isNotNull);
      expect(state.uploadedDocs.length, 1);
      expect(
        uploadedUrls,
        ['https://storage.test/signed/cnic_front|image/jpeg|4'],
      );

      final ok = await state.submitOnboarding(
        cityId: 'city-1',
        areaId: 'area-1',
        shopNameEn: 'Fresh Sabzi',
        shopNameUr: 'تازہ سبزی',
        ownerFullName: 'Ali',
        contactPhone: '+923001234567',
        shopAddress: 'Main Bazar',
        lat: 31.45,
        lng: 73.13,
        pickupEnabled: true,
        deliveryEnabled: true,
        defaultDeliveryFeePkr: 50,
      );

      expect(ok, isTrue);
      expect(state.uploadedDocs, isEmpty);
      expect(
        recorded.any((r) => r.url.path == '/api/v1/seller/onboarding'),
        isTrue,
      );
    });

    test('surfaces 409 UNRESOLVED_RESERVATIONS_EXIST on updateListing',
        () async {
      final apiClient = ApiClient(
        baseUrl: 'https://api.sabziwala.test',
        tokenProvider: () async => 'jwt-token',
        httpClient: MockClient((request) async {
          if (request.url.path == '/api/v1/seller/listings/l-1' &&
              request.method == 'PATCH') {
            return http.Response(
              jsonEncode({
                'error': {
                  'code': 'UNRESOLVED_RESERVATIONS_EXIST',
                  'message': 'Active reservations prevent stock_mode change.',
                },
              }),
              409,
            );
          }
          return http.Response('{}', 200);
        }),
      );

      final state = SellerState(apiClient: apiClient, isAuthenticated: true);
      final updated = await state.updateListing(
        'l-1',
        stockMode: 'TOGGLE',
      );

      expect(updated, isNull);
      expect(state.errorCode, 'UNRESOLVED_RESERVATIONS_EXIST');
    });

    test('order actions and setAuthenticated(false) reset', () async {
      final apiClient = ApiClient(
        baseUrl: 'https://api.sabziwala.test',
        tokenProvider: () async => 'jwt-token',
        httpClient: MockClient((request) async {
          if (request.url.path == '/api/v1/seller/orders/o-1/accept') {
            return _jsonResponse(
              _sellerOrderDetailJson(id: 'o-1', status: 'ACCEPTED'),
            );
          }
          if (request.url.path == '/api/v1/seller/orders/o-1/handover') {
            return _jsonResponse(
              _sellerOrderDetailJson(id: 'o-1', status: 'HANDED_OVER'),
            );
          }
          return _jsonResponse({});
        }),
      );

      final state = SellerState(apiClient: apiClient, isAuthenticated: true);
      final accepted = await state.acceptOrder('o-1', etaMinutes: 30);
      expect(accepted?.orderStatus, 'ACCEPTED');

      final handedOver = await state.handoverOrder(
        'o-1',
        cashReceived: true,
        collectedCashPkr: 300,
      );
      expect(handedOver?.orderStatus, 'HANDED_OVER');
      expect(state.selectedOrder, isNotNull);

      state.setAuthenticated(false);
      expect(state.selectedOrder, isNull);
      expect(state.ordersForTab(SellerOrderTab.newOrders), isEmpty);
    });
  });
}
