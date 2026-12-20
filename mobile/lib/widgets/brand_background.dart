import 'dart:ui';

import 'package:flutter/material.dart';

import 'produce_image.dart';

/// App-wide theme-aware background wrapper using `bg_light.jpeg` in Light Mode
/// and `bg_dark.jpeg` in Dark Mode.
///
/// - `subtle: false` renders the crisp full-bleed artwork (used on Login/Signup
///   and Splash screens).
/// - `subtle: true` applies a soft blur (`BackdropFilter`) and a high-opacity
///   surface tint (`~84%`) so inner screens keep brand continuity without
///   distracting from products, prices, or actions.
class BrandBackground extends StatelessWidget {
  const BrandBackground({
    super.key,
    required this.child,
    this.subtle = true,
    this.overlayOpacity = 0.85,
    this.blurSigma = 6.0,
  });

  final Widget child;
  final bool subtle;
  final double overlayOpacity;
  final double blurSigma;

  @override
  Widget build(BuildContext context) {
    final isDark = Theme.of(context).brightness == Brightness.dark;
    final assetPath = isDark ? kBgDarkAssetPath : kBgLightAssetPath;
    final fallbackColor =
        isDark ? const Color(0xFF0F172A) : const Color(0xFFF5FAF5);

    return Stack(
      fit: StackFit.expand,
      children: [
        Positioned.fill(
          child: Image.asset(
            assetPath,
            key: Key(
              subtle ? 'brand_bg_subtle_image' : 'brand_bg_crisp_image',
            ),
            fit: BoxFit.cover,
            errorBuilder: (_, _, _) => ColoredBox(color: fallbackColor),
          ),
        ),
        if (subtle)
          Positioned.fill(
            child: ClipRect(
              child: BackdropFilter(
                filter: ImageFilter.blur(sigmaX: blurSigma, sigmaY: blurSigma),
                child: ColoredBox(
                  color: fallbackColor.withValues(alpha: overlayOpacity),
                ),
              ),
            ),
          ),
        child,
      ],
    );
  }
}
