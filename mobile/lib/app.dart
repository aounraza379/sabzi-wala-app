import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:provider/provider.dart';

import 'l10n/app_localizations.dart';
import 'screens/auth_screen.dart';
import 'screens/home_shell.dart';
import 'state/app_state.dart';
import 'state/customer_state.dart';
import 'state/dispute_review_state.dart';
import 'state/notification_state.dart';
import 'state/seller_state.dart';

/// Root `MaterialApp` configured with EN/UR localization and automatic RTL.
class SabziWalaApp extends StatefulWidget {
  const SabziWalaApp({
    super.key,
    required this.appState,
    this.customerState,
    this.sellerState,
    this.disputeReviewState,
    this.notificationState,
  });

  final AppState appState;
  final CustomerState? customerState;
  final SellerState? sellerState;
  final DisputeReviewState? disputeReviewState;
  final NotificationState? notificationState;

  @override
  State<SabziWalaApp> createState() => _SabziWalaAppState();
}

class _SabziWalaAppState extends State<SabziWalaApp> {
  late final CustomerState _customerState;
  late final bool _ownsCustomerState;
  late final SellerState _sellerState;
  late final bool _ownsSellerState;
  late final DisputeReviewState _disputeReviewState;
  late final bool _ownsDisputeReviewState;
  late final NotificationState _notificationState;
  late final bool _ownsNotificationState;

  @override
  void initState() {
    super.initState();
    if (widget.customerState != null) {
      _customerState = widget.customerState!;
      _ownsCustomerState = false;
    } else {
      _customerState = CustomerState(
        apiClient: widget.appState.apiClient,
        isAuthenticated: widget.appState.isAuthenticated,
      );
      _ownsCustomerState = true;
    }
    if (widget.sellerState != null) {
      _sellerState = widget.sellerState!;
      _ownsSellerState = false;
    } else {
      _sellerState = SellerState(
        apiClient: widget.appState.apiClient,
        isAuthenticated: widget.appState.isAuthenticated,
      );
      _ownsSellerState = true;
    }
    if (widget.disputeReviewState != null) {
      _disputeReviewState = widget.disputeReviewState!;
      _ownsDisputeReviewState = false;
    } else {
      _disputeReviewState = DisputeReviewState(
        apiClient: widget.appState.apiClient,
        isAuthenticated: widget.appState.isAuthenticated,
      );
      _ownsDisputeReviewState = true;
    }
    if (widget.notificationState != null) {
      _notificationState = widget.notificationState!;
      _ownsNotificationState = false;
    } else {
      _notificationState = NotificationState(
        apiClient: widget.appState.apiClient,
        isAuthenticated: widget.appState.isAuthenticated,
      );
      _ownsNotificationState = true;
    }
    _syncAuthHooks();
  }

  void _syncAuthHooks() {
    final authed =
        widget.appState.isAuthenticated && !widget.appState.isLockedOut;
    _customerState.setAuthenticated(authed);
    _sellerState.setAuthenticated(authed);
    _disputeReviewState.setAuthenticated(authed);
    _notificationState.setAuthenticated(authed);
    widget.appState.onSignedIn = () async {
      _customerState.setAuthenticated(true);
      _sellerState.setAuthenticated(true);
      _disputeReviewState.setAuthenticated(true);
      final targetRole =
          widget.appState.mode == AppMode.seller ? 'seller' : 'customer';
      await _notificationState.onSignedIn(targetRole: targetRole);
      await _customerState.mergeGuestCartOnSignIn();
    };
    widget.appState.onBeforeSignOut = () async {
      await _notificationState.deactivateDeviceTokenBeforeSignOut();
    };
    widget.appState.onSignedOut = () {
      _customerState.setAuthenticated(false);
      _sellerState.setAuthenticated(false);
      _disputeReviewState.setAuthenticated(false);
      _notificationState.setAuthenticated(false);
    };
  }

  @override
  void dispose() {
    if (_ownsCustomerState) {
      _customerState.dispose();
    }
    if (_ownsSellerState) {
      _sellerState.dispose();
    }
    if (_ownsDisputeReviewState) {
      _disputeReviewState.dispose();
    }
    if (_ownsNotificationState) {
      _notificationState.dispose();
    }
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return MultiProvider(
      providers: [
        ChangeNotifierProvider<AppState>.value(value: widget.appState),
        ChangeNotifierProvider<CustomerState>.value(value: _customerState),
        ChangeNotifierProvider<SellerState>.value(value: _sellerState),
        ChangeNotifierProvider<DisputeReviewState>.value(
          value: _disputeReviewState,
        ),
        ChangeNotifierProvider<NotificationState>.value(
          value: _notificationState,
        ),
      ],
      child: Consumer<AppState>(
        builder: (context, state, _) {
          return MaterialApp(
            onGenerateTitle: (context) => AppLocalizations.of(context).appTitle,
            debugShowCheckedModeBanner: false,
            locale: state.locale,
            supportedLocales: const [
              Locale('en'),
              Locale('ur'),
            ],
            localizationsDelegates: const [
              AppLocalizations.delegate,
              GlobalMaterialLocalizations.delegate,
              GlobalWidgetsLocalizations.delegate,
              GlobalCupertinoLocalizations.delegate,
            ],
            theme: ThemeData(
              colorScheme: ColorScheme.fromSeed(seedColor: Colors.green),
              useMaterial3: true,
            ),
            home: _buildHome(state),
          );
        },
      ),
    );
  }

  Widget _buildHome(AppState state) {
    if (state.isBootstrapping) {
      return const _BootstrapLoadingScreen();
    }
    if (state.isLockedOut || state.isAuthenticated || !state.showAuthScreen) {
      return const HomeShell();
    }
    return const AuthScreen();
  }
}

class _BootstrapLoadingScreen extends StatelessWidget {
  const _BootstrapLoadingScreen();

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    return Scaffold(
      body: Center(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            const CircularProgressIndicator(),
            const SizedBox(height: 16),
            Text(l10n.loadingSession),
          ],
        ),
      ),
    );
  }
}
