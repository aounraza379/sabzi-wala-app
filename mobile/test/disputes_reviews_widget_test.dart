import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';
import 'package:sabzi_wala/core/api_client.dart';
import 'package:sabzi_wala/l10n/app_localizations.dart';
import 'package:sabzi_wala/screens/customer/order_detail_screen.dart';
import 'package:sabzi_wala/screens/disputes/evidence_picker_section.dart';
import 'package:sabzi_wala/screens/seller_order_detail_screen.dart';
import 'package:sabzi_wala/services/auth_service.dart';
import 'package:sabzi_wala/services/secure_storage_service.dart';
import 'package:sabzi_wala/state/app_state.dart';
import 'package:sabzi_wala/state/customer_state.dart';
import 'package:sabzi_wala/state/dispute_review_state.dart';
import 'package:sabzi_wala/state/seller_state.dart';

import 'fakes.dart';

const String _secretStoragePath = 'orders/ord-1/u-1/private-secret-file.jpg';

http.Response _jsonResp(Object body, [int status = 200]) =>
    http.Response.bytes(
      utf8.encode(jsonEncode(body)),
      status,
      headers: const {'content-type': 'application/json; charset=utf-8'},
    );

Map<String, dynamic> _customerOrderDetailJson({
  String id = 'ord-1',
  String orderStatus = 'DELIVERED_PENDING_CONFIRM',
  bool complaintOpen = false,
  bool canReview = false,
  String? issueWindowEndsAt = '2026-12-17T14:00:00Z',
  Map<String, dynamic>? codDiscrepancy,
}) {
  return {
    'id': id,
    'order_number': 'SW-2026-0001',
    'customer_id': 'u-1',
    'seller_id': 's-1',
    'city_id': 'c-1',
    'shop_name_en': 'Green Sabzi Shop',
    'shop_name_ur': 'گرین سبزی شاپ',
    'order_status': orderStatus,
    'payment_status': 'COD_COLLECTED',
    'delivery_status': 'HANDED_OVER',
    'fulfilment_type': 'DELIVERY',
    'schedule_type': 'IMMEDIATE',
    'unavailable_pref': 'ASK_ME_FIRST',
    'phone_masked': false,
    'contact_phone': '+923001234567',
    'items_subtotal_pkr': '400.00',
    'delivery_fee_pkr': '50.00',
    'platform_fee_pkr': '10.00',
    'total_cod_due_pkr': '460.00',
    'complaint_open': complaintOpen,
    'can_review': canReview,
    'handed_over_at': '2026-12-17T12:00:00Z',
    'issue_window_ends_at': issueWindowEndsAt,
    'cod_discrepancy': codDiscrepancy,
    'created_at': '2026-12-17T11:00:00Z',
    'updated_at': '2026-12-17T12:00:00Z',
    'items': [
      {
        'id': 'item-1',
        'listing_id': 'l-1',
        'snapshot_name_en': 'Fresh Tomatoes',
        'snapshot_name_ur': 'تازہ ٹماٹر',
        'snapshot_unit_type': 'kg',
        'snapshot_unit_price_pkr': '200.00',
        'original_quantity': '2.000',
        'original_line_total_pkr': '400.00',
        'active_quantity': '2.000',
        'active_line_total_pkr': '400.00',
        'line_status': 'ACTIVE',
      },
    ],
    'status_history': const [],
    'active_proposals': const [],
  };
}

Map<String, dynamic> _sellerOrderDetailJson({
  String id = 'ord-1',
  bool complaintOpen = true,
  Map<String, dynamic>? codDiscrepancy,
}) {
  return {
    'id': id,
    'order_number': 'SW-2026-0001',
    'customer_id': 'u-1',
    'customer_name': 'Ali Hassan',
    'seller_id': 's-1',
    'city_id': 'c-1',
    'order_status': 'DELIVERED_PENDING_CONFIRM',
    'payment_status': 'COD_COLLECTED',
    'delivery_status': 'HANDED_OVER',
    'fulfilment_type': 'DELIVERY',
    'schedule_type': 'IMMEDIATE',
    'unavailable_pref': 'ASK_ME_FIRST',
    'phone_masked': false,
    'contact_phone': '+923001234567',
    'items_subtotal_pkr': '400.00',
    'delivery_fee_pkr': '50.00',
    'platform_fee_pkr': '10.00',
    'commission_rate_bps': 500,
    'commission_amount_pkr': '20.00',
    'total_cod_due_pkr': '460.00',
    'complaint_open': complaintOpen,
    'cod_discrepancy': codDiscrepancy,
    'created_at': '2026-12-17T11:00:00Z',
    'updated_at': '2026-12-17T12:00:00Z',
    'items': const [],
    'stock_movements': const [],
    'status_history': const [],
    'active_proposals': const [],
  };
}

Widget _wrapWithProviders({
  required ApiClient apiClient,
  required Widget child,
  DisputeReviewState? disputeState,
  CustomerState? customerState,
  SellerState? sellerState,
}) {
  final storage = InMemorySecureStorageService();
  final gateway = FakeAuthGateway();
  final authService = AuthService(
    gateway: gateway,
    storage: storage,
    apiClient: apiClient,
  );
  final appState = AppState(
    authService: authService,
    storage: storage,
    apiClient: apiClient,
  );
  return MultiProvider(
    providers: [
      ChangeNotifierProvider<AppState>.value(value: appState),
      ChangeNotifierProvider<CustomerState>.value(
        value: customerState ??
            CustomerState(apiClient: apiClient, isAuthenticated: true),
      ),
      ChangeNotifierProvider<SellerState>.value(
        value: sellerState ??
            SellerState(apiClient: apiClient, isAuthenticated: true),
      ),
      ChangeNotifierProvider<DisputeReviewState>.value(
        value: disputeState ??
            DisputeReviewState(apiClient: apiClient, isAuthenticated: true),
      ),
    ],
    child: MaterialApp(
      locale: const Locale('en'),
      supportedLocales: const [Locale('en'), Locale('ur')],
      localizationsDelegates: const [
        AppLocalizations.delegate,
        GlobalMaterialLocalizations.delegate,
        GlobalWidgetsLocalizations.delegate,
        GlobalCupertinoLocalizations.delegate,
      ],
      home: child,
    ),
  );
}

void main() {
  testWidgets(
      'Customer files complaint with evidence, previews signed URL, deletes evidence, and never renders raw storage_path',
      (tester) async {
    var complaintFiled = false;
    var previewRequested = false;
    var deleteRequested = false;

    final apiClient = ApiClient(
      baseUrl: 'https://api.sabziwala.test',
      tokenProvider: () async => 'jwt',
      signedUrlUploader: (_, _, _) async {},
      httpClient: MockClient((req) async {
        if (req.method == 'GET' && req.url.path == '/api/v1/orders/ord-1') {
          return _jsonResp(
            _customerOrderDetailJson(complaintOpen: complaintFiled),
          );
        }
        if (req.method == 'POST' &&
            req.url.path == '/api/v1/disputes/evidence/upload-url') {
          return http.Response(
            jsonEncode({
              'bucket': 'dispute-evidence',
              'storage_path': _secretStoragePath,
              'upload_url': 'https://storage.test/put/1',
              'expires_in_seconds': 300,
            }),
            200,
          );
        }
        if (req.method == 'POST' &&
            req.url.path == '/api/v1/orders/ord-1/complaints') {
          complaintFiled = true;
          return http.Response(
            jsonEncode({
              'id': 'comp-1',
              'order_id': 'ord-1',
              'customer_id': 'u-1',
              'seller_id': 's-1',
              'complaint_type': 'SPOILED_ITEM',
              'description': 'Half the tomatoes were bruised',
              'status': 'OPEN',
              'created_at': '2026-12-17T12:15:00Z',
              'updated_at': '2026-12-17T12:15:00Z',
              'evidence_files': [
                {
                  'id': 'ev-1',
                  'complaint_id': 'comp-1',
                  'uploaded_by': 'u-1',
                  'storage_path': _secretStoragePath,
                  'mime_type': 'image/jpeg',
                  'file_size_bytes': 2048,
                  'created_at': '2026-12-17T12:15:00Z',
                },
              ],
            }),
            201,
          );
        }
        if (req.method == 'GET' &&
            req.url.path == '/api/v1/disputes/evidence/ev-1/signed-url') {
          previewRequested = true;
          return http.Response(
            jsonEncode({
              'evidence_id': 'ev-1',
              'bucket': 'dispute-evidence',
              'storage_path': _secretStoragePath,
              'signed_url': 'https://storage.test/signed/ev-1',
              'expires_in_seconds': 300,
            }),
            200,
          );
        }
        if (req.method == 'DELETE' &&
            req.url.path == '/api/v1/disputes/evidence/ev-1') {
          deleteRequested = true;
          return http.Response(
            jsonEncode({'deleted': true, 'evidence_id': 'ev-1'}),
            200,
          );
        }
        return http.Response('{}', 404);
      }),
    );

    await tester.pumpWidget(
      _wrapWithProviders(
        apiClient: apiClient,
        child: OrderDetailScreen(
          orderId: 'ord-1',
          now: () => DateTime.utc(2026, 12, 17, 12, 30, 0),
          evidencePicker: () async => const PickedEvidenceFile(
            bytes: [1, 2, 3, 4],
            mimeType: 'image/jpeg',
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();

    await tester.ensureVisible(find.byKey(const Key('file_complaint_button')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('file_complaint_button')));
    await tester.pumpAndSettle();

    await tester.enterText(
      find.byKey(const Key('complaint_description_field')),
      'Half the tomatoes were bruised',
    );
    await tester.tap(find.byKey(const Key('attach_evidence_button')));
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('pending_evidence_item_0')), findsOneWidget);
    expect(find.textContaining(_secretStoragePath), findsNothing);

    await tester.tap(find.byKey(const Key('complaint_submit_btn')));
    await tester.pumpAndSettle();

    expect(complaintFiled, isTrue);
    expect(find.byKey(const Key('submitted_evidence_ev-1')), findsOneWidget);
    expect(find.textContaining(_secretStoragePath), findsNothing);

    // Preview evidence via signed URL
    await tester.ensureVisible(find.byKey(const Key('preview_evidence_ev-1')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('preview_evidence_ev-1')));
    await tester.pumpAndSettle();

    expect(previewRequested, isTrue);
    expect(find.byKey(const Key('evidence_preview_dialog')), findsOneWidget);
    expect(find.textContaining(_secretStoragePath), findsNothing);

    await tester.tap(find.byKey(const Key('evidence_preview_close_btn')));
    await tester.pumpAndSettle();

    // Delete evidence
    await tester.tap(find.byKey(const Key('delete_evidence_ev-1')));
    await tester.pumpAndSettle();

    expect(deleteRequested, isTrue);
    expect(find.byKey(const Key('submitted_evidence_ev-1')), findsNothing);
  });

  testWidgets('Customer adds note on seller-filed COD discrepancy',
      (tester) async {
    var noteSubmitted = false;
    final apiClient = ApiClient(
      baseUrl: 'https://api.sabziwala.test',
      tokenProvider: () async => 'jwt',
      httpClient: MockClient((req) async {
        if (req.method == 'GET' && req.url.path == '/api/v1/orders/ord-1') {
          return _jsonResp(
            _customerOrderDetailJson(
              codDiscrepancy: {
                'id': 'cod-9',
                'order_id': 'ord-1',
                'reported_by': 's-1',
                'reported_by_role': 'seller',
                'expected_cash_pkr': '460.00',
                'claimed_cash_pkr': '400.00',
                'description': 'Customer paid 60 less',
                'status': 'OPEN',
                'created_at': '2026-12-17T12:05:00Z',
                'updated_at': '2026-12-17T12:05:00Z',
              },
            ),
          );
        }
        if (req.method == 'POST' &&
            req.url.path ==
                '/api/v1/orders/ord-1/cod-discrepancy/customer-note') {
          noteSubmitted = true;
          return http.Response(
            jsonEncode({
              'id': 'cod-9',
              'order_id': 'ord-1',
              'reported_by': 's-1',
              'reported_by_role': 'seller',
              'expected_cash_pkr': '460.00',
              'claimed_cash_pkr': '400.00',
              'description': 'Customer paid 60 less\n[Customer]: Paid 460 cash',
              'status': 'OPEN',
              'created_at': '2026-12-17T12:05:00Z',
              'updated_at': '2026-12-17T12:15:00Z',
              'evidence_files': const [],
            }),
            200,
          );
        }
        return http.Response('{}', 404);
      }),
    );

    await tester.pumpWidget(
      _wrapWithProviders(
        apiClient: apiClient,
        child: OrderDetailScreen(
          orderId: 'ord-1',
          now: () => DateTime.utc(2026, 12, 17, 12, 30, 0),
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('report_cod_discrepancy_button')), findsNothing);
    await tester.ensureVisible(
      find.byKey(const Key('add_customer_note_button')),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('add_customer_note_button')));
    await tester.pumpAndSettle();

    await tester.enterText(
      find.byKey(const Key('cod_customer_note_field')),
      'Paid 460 cash',
    );
    await tester.tap(find.byKey(const Key('cod_customer_note_submit_btn')));
    await tester.pumpAndSettle();

    expect(noteSubmitted, isTrue);
  });

  testWidgets(
      'Verified review card gated on canReview && !complaintOpen and submits review',
      (tester) async {
    int? submittedRating;
    final apiClient = ApiClient(
      baseUrl: 'https://api.sabziwala.test',
      tokenProvider: () async => 'jwt',
      httpClient: MockClient((req) async {
        if (req.method == 'GET' && req.url.path == '/api/v1/orders/ord-1') {
          return _jsonResp(
            _customerOrderDetailJson(
              orderStatus: 'COMPLETED',
              canReview: true,
              complaintOpen: false,
              issueWindowEndsAt: '2026-12-17T11:00:00Z',
            ),
          );
        }
        if (req.method == 'POST' &&
            req.url.path == '/api/v1/orders/ord-1/review') {
          final body = jsonDecode(req.body) as Map<String, dynamic>;
          submittedRating = body['rating'] as int?;
          return http.Response(
            jsonEncode({
              'id': 'rev-1',
              'order_id': 'ord-1',
              'customer_id': 'u-1',
              'seller_id': 's-1',
              'rating': submittedRating ?? 4,
              'comment_text': body['comment_text'],
              'image_paths': const [],
              'moderation_status': 'VISIBLE',
              'created_at': '2026-12-17T13:00:00Z',
            }),
            201,
          );
        }
        return http.Response('{}', 404);
      }),
    );

    await tester.pumpWidget(
      _wrapWithProviders(
        apiClient: apiClient,
        child: OrderDetailScreen(
          orderId: 'ord-1',
          now: () => DateTime.utc(2026, 12, 17, 13, 0, 0),
        ),
      ),
    );
    await tester.pumpAndSettle();

    // Expired issue window hides complaint button
    expect(find.byKey(const Key('file_complaint_button')), findsNothing);

    await tester.ensureVisible(find.byKey(const Key('review_star_4')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('review_star_4')));
    await tester.enterText(
      find.byKey(const Key('review_comment_field')),
      'Great quality!',
    );
    await tester.ensureVisible(find.byKey(const Key('submit_review_button')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('submit_review_button')));
    await tester.pumpAndSettle();

    expect(submittedRating, 4);
    expect(find.byKey(const Key('review_submitted_card')), findsOneWidget);
  });

  testWidgets('Review card is blocked when complaintOpen is true',
      (tester) async {
    final apiClient = ApiClient(
      baseUrl: 'https://api.sabziwala.test',
      tokenProvider: () async => 'jwt',
      httpClient: MockClient((req) async {
        return _jsonResp(
          _customerOrderDetailJson(
            orderStatus: 'COMPLETED',
            canReview: true,
            complaintOpen: true,
          ),
        );
      }),
    );

    await tester.pumpWidget(
      _wrapWithProviders(
        apiClient: apiClient,
        child: OrderDetailScreen(
          orderId: 'ord-1',
          now: () => DateTime.utc(2026, 12, 17, 12, 30, 0),
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('verified_review_card')), findsNothing);
    await tester.scrollUntilVisible(
      find.byKey(const Key('review_blocked_notice')),
      200,
    );
    expect(find.byKey(const Key('review_blocked_notice')), findsOneWidget);
  });

  testWidgets('Seller responds to complaint with prefilled complaintId',
      (tester) async {
    String? respondedComplaintId;
    String? sellerResponseSent;

    final apiClient = ApiClient(
      baseUrl: 'https://api.sabziwala.test',
      tokenProvider: () async => 'jwt',
      signedUrlUploader: (_, _, _) async {},
      httpClient: MockClient((req) async {
        if (req.method == 'GET' &&
            req.url.path == '/api/v1/seller/orders/ord-1') {
          return http.Response(
            jsonEncode(_sellerOrderDetailJson(complaintOpen: true)),
            200,
          );
        }
        if (req.method == 'POST' &&
            req.url.path == '/api/v1/complaints/comp-55/seller-response') {
          respondedComplaintId = 'comp-55';
          final body = jsonDecode(req.body) as Map<String, dynamic>;
          sellerResponseSent = body['seller_response'] as String?;
          return http.Response(
            jsonEncode({
              'id': 'comp-55',
              'order_id': 'ord-1',
              'customer_id': 'u-1',
              'seller_id': 's-1',
              'complaint_type': 'WRONG_WEIGHT',
              'description': 'Short by 200g',
              'seller_response': sellerResponseSent,
              'status': 'OPEN',
              'created_at': '2026-12-17T12:15:00Z',
              'updated_at': '2026-12-17T12:20:00Z',
              'evidence_files': const [],
            }),
            200,
          );
        }
        return http.Response('{}', 404);
      }),
    );

    await tester.pumpWidget(
      _wrapWithProviders(
        apiClient: apiClient,
        child: const SellerOrderDetailScreen(
          orderId: 'ord-1',
          initialComplaintId: 'comp-55',
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('seller_dispute_card')), findsOneWidget);
    await tester.tap(find.byKey(const Key('seller_respond_complaint_btn')));
    await tester.pumpAndSettle();

    await tester.enterText(
      find.byKey(const Key('seller_complaint_response_field')),
      'Weighed on digital scale before packing.',
    );
    await tester.tap(
      find.byKey(const Key('seller_complaint_response_submit_btn')),
    );
    await tester.pumpAndSettle();

    expect(respondedComplaintId, 'comp-55');
    expect(sellerResponseSent, 'Weighed on digital scale before packing.');
    expect(find.byKey(const Key('seller_response_text')), findsOneWidget);
  });
}
