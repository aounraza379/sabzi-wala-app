import 'package:flutter/material.dart';

/// Zero-dependency theme-aware animated shimmer placeholder box.
class ShimmerBox extends StatefulWidget {
  const ShimmerBox({
    super.key,
    required this.width,
    required this.height,
    this.borderRadius = 8,
  });

  final double width;
  final double height;
  final double borderRadius;

  @override
  State<ShimmerBox> createState() => _ShimmerBoxState();
}

class _ShimmerBoxState extends State<ShimmerBox>
    with SingleTickerProviderStateMixin {
  late final AnimationController _controller;

  @override
  void initState() {
    super.initState();
    _controller = AnimationController(
      vsync: this,
      duration: const Duration(milliseconds: 1200),
    )..repeat();
  }

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final isDark = Theme.of(context).brightness == Brightness.dark;
    final baseColor =
        isDark ? const Color(0xFF1E293B) : const Color(0xFFE2E8F0);
    final highlightColor =
        isDark ? const Color(0xFF334155) : const Color(0xFFF1F5F9);

    return AnimatedBuilder(
      animation: _controller,
      builder: (context, _) {
        final slide = (_controller.value * 2.0) - 1.0;
        return Container(
          width: widget.width,
          height: widget.height,
          decoration: BoxDecoration(
            borderRadius: BorderRadius.circular(widget.borderRadius),
            gradient: LinearGradient(
              begin: Alignment(slide - 1.0, 0),
              end: Alignment(slide + 1.0, 0),
              colors: [baseColor, highlightColor, baseColor],
              stops: const [0.1, 0.5, 0.9],
            ),
          ),
        );
      },
    );
  }
}

/// Skeleton card matching the Discovery shop card layout.
class ShopCardSkeleton extends StatelessWidget {
  const ShopCardSkeleton({super.key});

  @override
  Widget build(BuildContext context) {
    return const Card(
      child: Padding(
        padding: EdgeInsets.all(12),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            ShimmerBox(width: 48, height: 48, borderRadius: 12),
            SizedBox(width: 12),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      Expanded(
                        child: ShimmerBox(
                          width: double.infinity,
                          height: 16,
                          borderRadius: 6,
                        ),
                      ),
                      SizedBox(width: 12),
                      ShimmerBox(width: 60, height: 24, borderRadius: 12),
                    ],
                  ),
                  SizedBox(height: 10),
                  Row(
                    children: [
                      ShimmerBox(width: 72, height: 12, borderRadius: 4),
                      SizedBox(width: 12),
                      ShimmerBox(width: 96, height: 12, borderRadius: 4),
                    ],
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}

/// Skeleton card matching produce listings, cart rows, and notification rows.
class ListingRowSkeleton extends StatelessWidget {
  const ListingRowSkeleton({super.key});

  @override
  Widget build(BuildContext context) {
    return const Card(
      child: Padding(
        padding: EdgeInsets.all(12),
        child: Row(
          children: [
            ShimmerBox(width: 56, height: 56, borderRadius: 12),
            SizedBox(width: 12),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  ShimmerBox(width: 150, height: 15, borderRadius: 6),
                  SizedBox(height: 8),
                  ShimmerBox(width: 100, height: 12, borderRadius: 4),
                  SizedBox(height: 6),
                  ShimmerBox(width: 70, height: 11, borderRadius: 4),
                ],
              ),
            ),
            SizedBox(width: 8),
            ShimmerBox(width: 76, height: 34, borderRadius: 16),
          ],
        ),
      ),
    );
  }
}

/// Skeleton card matching customer & seller order cards.
class OrderCardSkeleton extends StatelessWidget {
  const OrderCardSkeleton({super.key});

  @override
  Widget build(BuildContext context) {
    return const Card(
      child: Padding(
        padding: EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              mainAxisAlignment: MainAxisAlignment.spaceBetween,
              children: [
                ShimmerBox(width: 120, height: 16, borderRadius: 6),
                ShimmerBox(width: 74, height: 16, borderRadius: 6),
              ],
            ),
            SizedBox(height: 8),
            ShimmerBox(width: 160, height: 13, borderRadius: 4),
            SizedBox(height: 10),
            Row(
              children: [
                ShimmerBox(width: 72, height: 24, borderRadius: 12),
                SizedBox(width: 8),
                ShimmerBox(width: 68, height: 24, borderRadius: 12),
                SizedBox(width: 8),
                ShimmerBox(width: 80, height: 24, borderRadius: 12),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

/// Reusable scrollable list of skeleton cards for loading states.
class SkeletonList extends StatelessWidget {
  const SkeletonList({
    super.key,
    required this.itemBuilder,
    this.itemCount = 5,
    this.padding = const EdgeInsets.all(12),
  });

  final IndexedWidgetBuilder itemBuilder;
  final int itemCount;
  final EdgeInsetsGeometry padding;

  @override
  Widget build(BuildContext context) {
    return ListView.separated(
      padding: padding,
      physics: const NeverScrollableScrollPhysics(),
      itemCount: itemCount,
      separatorBuilder: (_, _) => const SizedBox(height: 8),
      itemBuilder: itemBuilder,
    );
  }
}
