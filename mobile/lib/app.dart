import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:provider/provider.dart';

import 'l10n/app_localizations.dart';
import 'models/seller.dart';
import 'screens/auth_screen.dart';
import 'screens/home_shell.dart';
import 'services/local_cache_service.dart';
import 'state/app_state.dart';
import 'state/customer_state.dart';
import 'state/dispute_review_state.dart';
import 'state/notification_state.dart';
import 'state/seller_state.dart';
import 'widgets/brand_background.dart';
import 'widgets/produce_image.dart';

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
      final isSellerMode = widget.appState.mode == AppMode.seller;
      final targetRole = isSellerMode ? 'seller' : 'customer';
      await _notificationState.onSignedIn(targetRole: targetRole);
      await _customerState.mergeGuestCartOnSignIn();
      if (isSellerMode) {
        if (widget.appState.sellerStatus == SellerStatus.verifiedActive) {
          unawaited(
            _sellerState.loadOrders(SellerOrderTab.newOrders, silent: true),
          );
          unawaited(_sellerState.loadCatalogue(silent: true));
        }
      } else {
        unawaited(_customerState.loadOrders(silent: true));
      }
    };
    widget.appState.onBeforeSignOut = () async {
      await _notificationState.deactivateDeviceTokenBeforeSignOut();
    };
    widget.appState.onSignedOut = () {
      _customerState.setAuthenticated(false);
      _sellerState.setAuthenticated(false);
      _disputeReviewState.setAuthenticated(false);
      _notificationState.setAuthenticated(false);
      unawaited(const LocalCacheService().clearUserCaches());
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
            themeMode: state.themeMode,
            theme: _buildAppTheme(),
            darkTheme: _buildDarkTheme(),
            home: _buildHome(state),
          );
        },
      ),
    );
  }

  ThemeData _buildAppTheme() {
    const primaryGreen = Color(0xFF1B5E20);
    const secondaryGreen = Color(0xFF2E7D32);
    const softMintBg = Color(0xFFF5FAF5);
    const subtleBorder = Color(0xFFDCECDD);

    final colorScheme = ColorScheme.fromSeed(
      seedColor: primaryGreen,
      primary: primaryGreen,
      secondary: secondaryGreen,
      surface: Colors.white,
    );

    return ThemeData(
      useMaterial3: true,
      colorScheme: colorScheme,
      scaffoldBackgroundColor: softMintBg,
      appBarTheme: const AppBarTheme(
        backgroundColor: primaryGreen,
        foregroundColor: Colors.white,
        elevation: 0,
        centerTitle: false,
      ),
      tabBarTheme: const TabBarThemeData(
        labelColor: Colors.white,
        unselectedLabelColor: Colors.white70,
        indicatorColor: Colors.white,
      ),
      cardTheme: CardThemeData(
        color: Colors.white,
        elevation: 0.5,
        shadowColor: const Color(0x141B5E20),
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(14),
          side: const BorderSide(color: subtleBorder, width: 1),
        ),
      ),
      filledButtonTheme: FilledButtonThemeData(
        style: FilledButton.styleFrom(
          backgroundColor: primaryGreen,
          foregroundColor: Colors.white,
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(12),
          ),
          padding: const EdgeInsets.symmetric(horizontal: 18, vertical: 13),
          textStyle: const TextStyle(fontWeight: FontWeight.w600),
        ),
      ),
      outlinedButtonTheme: OutlinedButtonThemeData(
        style: OutlinedButton.styleFrom(
          foregroundColor: primaryGreen,
          side: const BorderSide(color: Color(0xFF81C784)),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(12),
          ),
          padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
        ),
      ),
      inputDecorationTheme: InputDecorationTheme(
        filled: true,
        fillColor: Colors.white,
        border: OutlineInputBorder(
          borderRadius: BorderRadius.circular(12),
          borderSide: const BorderSide(color: Color(0xFFC8E6C9)),
        ),
        enabledBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(12),
          borderSide: const BorderSide(color: Color(0xFFC8E6C9)),
        ),
        focusedBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(12),
          borderSide: const BorderSide(color: primaryGreen, width: 1.6),
        ),
        contentPadding: const EdgeInsets.symmetric(
          horizontal: 14,
          vertical: 12,
        ),
      ),
    );
  }

  ThemeData _buildDarkTheme() {
    const brandGreen = Color(0xFF4CAF50);
    const buttonGreen = Color(0xFF2E7D32);
    const appBarGreen = Color(0xFF14351A);
    const darkBg = Color(0xFF0F172A);
    const darkSurface = Color(0xFF1E293B);
    const darkBorder = Color(0xFF334155);

    final colorScheme = ColorScheme.fromSeed(
      seedColor: const Color(0xFF1B5E20),
      brightness: Brightness.dark,
      primary: brandGreen,
      secondary: const Color(0xFF81C784),
      surface: darkSurface,
    );

    return ThemeData(
      useMaterial3: true,
      brightness: Brightness.dark,
      colorScheme: colorScheme,
      scaffoldBackgroundColor: darkBg,
      appBarTheme: const AppBarTheme(
        backgroundColor: appBarGreen,
        foregroundColor: Colors.white,
        elevation: 0,
        centerTitle: false,
      ),
      tabBarTheme: const TabBarThemeData(
        labelColor: Colors.white,
        unselectedLabelColor: Colors.white70,
        indicatorColor: Color(0xFF81C784),
      ),
      drawerTheme: const DrawerThemeData(
        backgroundColor: darkBg,
      ),
      navigationBarTheme: NavigationBarThemeData(
        backgroundColor: darkSurface,
        indicatorColor: const Color(0xFF1B5E20),
        labelTextStyle: WidgetStateProperty.all(
          const TextStyle(fontSize: 12, fontWeight: FontWeight.w500),
        ),
      ),
      cardTheme: CardThemeData(
        color: darkSurface.withValues(alpha: 0.94),
        elevation: 1,
        shadowColor: Colors.black45,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(14),
          side: const BorderSide(color: darkBorder, width: 1),
        ),
      ),
      filledButtonTheme: FilledButtonThemeData(
        style: FilledButton.styleFrom(
          backgroundColor: buttonGreen,
          foregroundColor: Colors.white,
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(12),
          ),
          padding: const EdgeInsets.symmetric(horizontal: 18, vertical: 13),
          textStyle: const TextStyle(fontWeight: FontWeight.w600),
        ),
      ),
      outlinedButtonTheme: OutlinedButtonThemeData(
        style: OutlinedButton.styleFrom(
          foregroundColor: const Color(0xFF81C784),
          side: const BorderSide(color: brandGreen),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(12),
          ),
          padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
        ),
      ),
      inputDecorationTheme: InputDecorationTheme(
        filled: true,
        fillColor: darkSurface,
        border: OutlineInputBorder(
          borderRadius: BorderRadius.circular(12),
          borderSide: const BorderSide(color: Color(0xFF475569)),
        ),
        enabledBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(12),
          borderSide: const BorderSide(color: Color(0xFF475569)),
        ),
        focusedBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(12),
          borderSide: const BorderSide(color: brandGreen, width: 1.6),
        ),
        contentPadding: const EdgeInsets.symmetric(
          horizontal: 14,
          vertical: 12,
        ),
      ),
    );
  }

  Widget _buildHome(AppState state) {
    if (state.isBootstrapping) {
      return const _BrandSplashScreen();
    }
    if (state.isLockedOut || state.isAuthenticated || !state.showAuthScreen) {
      return const HomeShell();
    }
    return const AuthScreen();
  }
}

class _BrandSplashScreen extends StatelessWidget {
  const _BrandSplashScreen();

  @override
  Widget build(BuildContext context) {
    final isDark = Theme.of(context).brightness == Brightness.dark;
    return Scaffold(
      key: const Key('brand_splash_screen'),
      body: BrandBackground(
        subtle: false,
        child: SafeArea(
          child: Center(
            child: Container(
              padding: const EdgeInsets.all(10),
              decoration: BoxDecoration(
                color: isDark
                    ? const Color(0xFF1E293B).withValues(alpha: 0.92)
                    : Colors.white.withValues(alpha: 0.95),
                borderRadius: BorderRadius.circular(28),
                boxShadow: [
                  BoxShadow(
                    color: Colors.black.withValues(alpha: isDark ? 0.45 : 0.16),
                    blurRadius: 24,
                    offset: const Offset(0, 10),
                  ),
                ],
              ),
              child: ClipRRect(
                borderRadius: BorderRadius.circular(20),
                child: Image.asset(
                  kLogoAssetPath,
                  key: const Key('splash_logo_image'),
                  width: 132,
                  height: 132,
                  fit: BoxFit.cover,
                  errorBuilder: (_, _, _) => Container(
                    width: 132,
                    height: 132,
                    color: const Color(0xFFE8F5E9),
                    alignment: Alignment.center,
                    child: const Icon(
                      Icons.eco_rounded,
                      size: 64,
                      color: Color(0xFF1B5E20),
                    ),
                  ),
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}
