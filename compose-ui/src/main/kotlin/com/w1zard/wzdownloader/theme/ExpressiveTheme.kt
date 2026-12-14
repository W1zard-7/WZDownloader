package com.w1zard.wzdownloader.theme

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.ColorScheme
import androidx.compose.material3.ExperimentalMaterial3ExpressiveApi
import androidx.compose.material3.MaterialExpressiveTheme
import androidx.compose.material3.MotionScheme
import androidx.compose.material3.Shapes
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

data class SeedOption(
    val key: String,
    val label: String,
    val previewColor: Color
)

val SEED_OPTIONS = listOf(
    SeedOption("indigo", "经典靛紫", Color(0xFF636BBD)),
    SeedOption("blue", "Google 蓝", Color(0xFF2B7CD3)),
    SeedOption("emerald", "翡翠绿", Color(0xFF1F8E5A)),
    SeedOption("amber", "琥珀橙", Color(0xFFC88412)),
    SeedOption("rose", "樱花粉", Color(0xFFC45875)),
)

fun buildExpressiveColorScheme(seed: String, dark: Boolean): ColorScheme = when (seed) {
    "blue" -> if (dark) darkColorScheme(
        primary = Color(0xFF9ECAFF),
        onPrimary = Color(0xFF003258),
        primaryContainer = Color(0xFF00497D),
        onPrimaryContainer = Color(0xFFD1E4FF),
        secondary = Color(0xFFBBC7DB),
        onSecondary = Color(0xFF253140),
        secondaryContainer = Color(0xFF3B4858),
        onSecondaryContainer = Color(0xFFD7E3F7),
        tertiary = Color(0xFFD6BEE4),
        tertiaryContainer = Color(0xFF523F5F),
        onTertiaryContainer = Color(0xFFF2DAFF),
        background = Color(0xFF101418),
        onBackground = Color(0xFFE1E2E8),
        surface = Color(0xFF101418),
        onSurface = Color(0xFFE1E2E8),
        surfaceVariant = Color(0xFF43474E),
        onSurfaceVariant = Color(0xFFC3C7CF),
        surfaceContainerLowest = Color(0xFF0B0E13),
        surfaceContainerLow = Color(0xFF191C20),
        surfaceContainer = Color(0xFF1D2024),
        surfaceContainerHigh = Color(0xFF272A2F),
        surfaceContainerHighest = Color(0xFF32353A),
        outline = Color(0xFF8D9199),
        outlineVariant = Color(0xFF43474E),
    ) else lightColorScheme(
        primary = Color(0xFF1960A5),
        onPrimary = Color(0xFFFFFFFF),
        primaryContainer = Color(0xFFD1E4FF),
        onPrimaryContainer = Color(0xFF001D36),
        secondary = Color(0xFF535F70),
        onSecondary = Color(0xFFFFFFFF),
        secondaryContainer = Color(0xFFD7E3F7),
        onSecondaryContainer = Color(0xFF101C2B),
        tertiary = Color(0xFF6B5778),
        tertiaryContainer = Color(0xFFF2DAFF),
        onTertiaryContainer = Color(0xFF251431),
        background = Color(0xFFF8F9FF),
        onBackground = Color(0xFF191C20),
        surface = Color(0xFFF8F9FF),
        onSurface = Color(0xFF191C20),
        surfaceVariant = Color(0xFFDFE2EB),
        onSurfaceVariant = Color(0xFF43474E),
        surfaceContainerLowest = Color(0xFFFFFFFF),
        surfaceContainerLow = Color(0xFFF2F3FA),
        surfaceContainer = Color(0xFFECEEF4),
        surfaceContainerHigh = Color(0xFFE6E8EE),
        surfaceContainerHighest = Color(0xFFE1E2E8),
        outline = Color(0xFF73777F),
        outlineVariant = Color(0xFFC3C7CF),
    )

    "emerald" -> if (dark) darkColorScheme(
        primary = Color(0xFF86D6A5),
        onPrimary = Color(0xFF003820),
        primaryContainer = Color(0xFF005231),
        onPrimaryContainer = Color(0xFFA2F2BF),
        secondary = Color(0xFFB4CCBD),
        onSecondary = Color(0xFF20352A),
        secondaryContainer = Color(0xFF364B3F),
        onSecondaryContainer = Color(0xFFD0E8D8),
        tertiary = Color(0xFFA4CDDE),
        tertiaryContainer = Color(0xFF234C5A),
        onTertiaryContainer = Color(0xFFC0E9FA),
        background = Color(0xFF0F1512),
        onBackground = Color(0xFFDFE4DF),
        surface = Color(0xFF0F1512),
        onSurface = Color(0xFFDFE4DF),
        surfaceVariant = Color(0xFF404943),
        onSurfaceVariant = Color(0xFFBFC9C2),
        surfaceContainerLowest = Color(0xFF0A0F0D),
        surfaceContainerLow = Color(0xFF171D1A),
        surfaceContainer = Color(0xFF1B211E),
        surfaceContainerHigh = Color(0xFF252B28),
        surfaceContainerHighest = Color(0xFF303633),
        outline = Color(0xFF89938D),
        outlineVariant = Color(0xFF404943),
    ) else lightColorScheme(
        primary = Color(0xFF136B43),
        onPrimary = Color(0xFFFFFFFF),
        primaryContainer = Color(0xFFA2F2BF),
        onPrimaryContainer = Color(0xFF002111),
        secondary = Color(0xFF4D6356),
        onSecondary = Color(0xFFFFFFFF),
        secondaryContainer = Color(0xFFD0E8D8),
        onSecondaryContainer = Color(0xFF0B1F16),
        tertiary = Color(0xFF3C6472),
        tertiaryContainer = Color(0xFFC0E9FA),
        onTertiaryContainer = Color(0xFF001F28),
        background = Color(0xFFF5FBF6),
        onBackground = Color(0xFF171D1A),
        surface = Color(0xFFF5FBF6),
        onSurface = Color(0xFF171D1A),
        surfaceVariant = Color(0xFFDBE5DD),
        onSurfaceVariant = Color(0xFF404943),
        surfaceContainerLowest = Color(0xFFFFFFFF),
        surfaceContainerLow = Color(0xFFEFF5F0),
        surfaceContainer = Color(0xFFE9EFEA),
        surfaceContainerHigh = Color(0xFFE3EAE4),
        surfaceContainerHighest = Color(0xFFDFE4DF),
        outline = Color(0xFF707973),
        outlineVariant = Color(0xFFBFC9C2),
    )

    "amber" -> if (dark) darkColorScheme(
        primary = Color(0xFFFFB958),
        onPrimary = Color(0xFF452B00),
        primaryContainer = Color(0xFF633F00),
        onPrimaryContainer = Color(0xFFFFDDB5),
        secondary = Color(0xFFDEC2A2),
        onSecondary = Color(0xFF3F2D17),
        secondaryContainer = Color(0xFF57432B),
        onSecondaryContainer = Color(0xFFFBDEBC),
        tertiary = Color(0xFFBACD9F),
        tertiaryContainer = Color(0xFF3C4D28),
        onTertiaryContainer = Color(0xFFD6E9B9),
        background = Color(0xFF17130E),
        onBackground = Color(0xFFEBE1D9),
        surface = Color(0xFF17130E),
        onSurface = Color(0xFFEBE1D9),
        surfaceVariant = Color(0xFF4F4539),
        onSurfaceVariant = Color(0xFFD3C4B4),
        surfaceContainerLowest = Color(0xFF120E09),
        surfaceContainerLow = Color(0xFF201B16),
        surfaceContainer = Color(0xFF241F1A),
        surfaceContainerHigh = Color(0xFF2F2924),
        surfaceContainerHighest = Color(0xFF3A342E),
        outline = Color(0xFF9C8E80),
        outlineVariant = Color(0xFF4F4539),
    ) else lightColorScheme(
        primary = Color(0xFF825500),
        onPrimary = Color(0xFFFFFFFF),
        primaryContainer = Color(0xFFFFDDB5),
        onPrimaryContainer = Color(0xFF2A1800),
        secondary = Color(0xFF705B41),
        onSecondary = Color(0xFFFFFFFF),
        secondaryContainer = Color(0xFFFBDEBC),
        onSecondaryContainer = Color(0xFF271905),
        tertiary = Color(0xFF53643E),
        tertiaryContainer = Color(0xFFD6E9B9),
        onTertiaryContainer = Color(0xFF121F03),
        background = Color(0xFFFFF8F4),
        onBackground = Color(0xFF201B16),
        surface = Color(0xFFFFF8F4),
        onSurface = Color(0xFF201B16),
        surfaceVariant = Color(0xFFF0E0D0),
        onSurfaceVariant = Color(0xFF4F4539),
        surfaceContainerLowest = Color(0xFFFFFFFF),
        surfaceContainerLow = Color(0xFFFAF2EC),
        surfaceContainer = Color(0xFFF4EDE6),
        surfaceContainerHigh = Color(0xFFEFE7E0),
        surfaceContainerHighest = Color(0xFFEBE1D9),
        outline = Color(0xFF817567),
        outlineVariant = Color(0xFFD3C4B4),
    )

    "rose" -> if (dark) darkColorScheme(
        primary = Color(0xFFFFB1C5),
        onPrimary = Color(0xFF541D30),
        primaryContainer = Color(0xFF703346),
        onPrimaryContainer = Color(0xFFFFD9E1),
        secondary = Color(0xFFE3BDC5),
        onSecondary = Color(0xFF422930),
        secondaryContainer = Color(0xFF5B3F46),
        onSecondaryContainer = Color(0xFFFFD9E1),
        tertiary = Color(0xFFEFBD94),
        tertiaryContainer = Color(0xFF613F1F),
        onTertiaryContainer = Color(0xFFFFDCBE),
        background = Color(0xFF191114),
        onBackground = Color(0xFFEFDFE2),
        surface = Color(0xFF191114),
        onSurface = Color(0xFFEFDFE2),
        surfaceVariant = Color(0xFF524347),
        onSurfaceVariant = Color(0xFFD6C2C6),
        surfaceContainerLowest = Color(0xFF140C0E),
        surfaceContainerLow = Color(0xFF22191C),
        surfaceContainer = Color(0xFF261D20),
        surfaceContainerHigh = Color(0xFF31282B),
        surfaceContainerHighest = Color(0xFF3C3235),
        outline = Color(0xFF9F8C90),
        outlineVariant = Color(0xFF524347),
    ) else lightColorScheme(
        primary = Color(0xFF8C4A5E),
        onPrimary = Color(0xFFFFFFFF),
        primaryContainer = Color(0xFFFFD9E1),
        onPrimaryContainer = Color(0xFF3A071B),
        secondary = Color(0xFF74565D),
        onSecondary = Color(0xFFFFFFFF),
        secondaryContainer = Color(0xFFFFD9E1),
        onSecondaryContainer = Color(0xFF2B151B),
        tertiary = Color(0xFF7C5635),
        tertiaryContainer = Color(0xFFFFDCBE),
        onTertiaryContainer = Color(0xFF2E1500),
        background = Color(0xFFFFF8F8),
        onBackground = Color(0xFF22191C),
        surface = Color(0xFFFFF8F8),
        onSurface = Color(0xFF22191C),
        surfaceVariant = Color(0xFFF3DDE1),
        onSurfaceVariant = Color(0xFF524347),
        surfaceContainerLowest = Color(0xFFFFFFFF),
        surfaceContainerLow = Color(0xFFFCF0F2),
        surfaceContainer = Color(0xFFF6EBED),
        surfaceContainerHigh = Color(0xFFF0E5E7),
        surfaceContainerHighest = Color(0xFFEFDFE2),
        outline = Color(0xFF847377),
        outlineVariant = Color(0xFFD6C2C6),
    )

    else -> if (dark) darkColorScheme(
        primary = Color(0xFFBDC2FF),
        onPrimary = Color(0xFF242B61),
        primaryContainer = Color(0xFF3B4279),
        onPrimaryContainer = Color(0xFFDFE0FF),
        secondary = Color(0xFFC5C4DD),
        onSecondary = Color(0xFF2E2F42),
        secondaryContainer = Color(0xFF444559),
        onSecondaryContainer = Color(0xFFE1E0F9),
        tertiary = Color(0xFFE8B9D5),
        tertiaryContainer = Color(0xFF5E3C52),
        onTertiaryContainer = Color(0xFFFFD8EE),
        background = Color(0xFF121318),
        onBackground = Color(0xFFE3E1E9),
        surface = Color(0xFF121318),
        onSurface = Color(0xFFE3E1E9),
        surfaceVariant = Color(0xFF45464F),
        onSurfaceVariant = Color(0xFFC6C5D0),
        surfaceContainerLowest = Color(0xFF0D0E13),
        surfaceContainerLow = Color(0xFF1A1B21),
        surfaceContainer = Color(0xFF1E1F26),
        surfaceContainerHigh = Color(0xFF282A31),
        surfaceContainerHighest = Color(0xFF33343C),
        outline = Color(0xFF90909A),
        outlineVariant = Color(0xFF45464F),
    ) else lightColorScheme(
        primary = Color(0xFF525A92),
        onPrimary = Color(0xFFFFFFFF),
        primaryContainer = Color(0xFFDFE0FF),
        onPrimaryContainer = Color(0xFF0D154B),
        secondary = Color(0xFF5B5D72),
        onSecondary = Color(0xFFFFFFFF),
        secondaryContainer = Color(0xFFE0E0F9),
        onSecondaryContainer = Color(0xFF181A2C),
        tertiary = Color(0xFF77536B),
        tertiaryContainer = Color(0xFFFFD8EE),
        onTertiaryContainer = Color(0xFF2D1126),
        background = Color(0xFFFAF8FF),
        onBackground = Color(0xFF1A1B21),
        surface = Color(0xFFFAF8FF),
        onSurface = Color(0xFF1A1B21),
        surfaceVariant = Color(0xFFE3E1EC),
        onSurfaceVariant = Color(0xFF45464F),
        surfaceContainerLowest = Color(0xFFFFFFFF),
        surfaceContainerLow = Color(0xFFF4F3FA),
        surfaceContainer = Color(0xFFEEEDF4),
        surfaceContainerHigh = Color(0xFFE8E7EF),
        surfaceContainerHighest = Color(0xFFE3E1E9),
        outline = Color(0xFF767680),
        outlineVariant = Color(0xFFC6C5D0),
    )
}

private val ExpressiveShapes = Shapes(
    extraSmall = RoundedCornerShape(8.dp),
    small = RoundedCornerShape(12.dp),
    medium = RoundedCornerShape(18.dp),
    large = RoundedCornerShape(24.dp),
    extraLarge = RoundedCornerShape(32.dp),
)

private val ExpressiveTypography = Typography(
    headlineMedium = TextStyle(fontFamily = FontFamily.Default, fontWeight = FontWeight.Bold, fontSize = 26.sp, lineHeight = 34.sp, letterSpacing = (-0.3).sp),
    headlineSmall = TextStyle(fontFamily = FontFamily.Default, fontWeight = FontWeight.Bold, fontSize = 22.sp, lineHeight = 28.sp),
    titleLarge = TextStyle(fontFamily = FontFamily.Default, fontWeight = FontWeight.Bold, fontSize = 18.sp, lineHeight = 24.sp),
    titleMedium = TextStyle(fontFamily = FontFamily.Default, fontWeight = FontWeight.SemiBold, fontSize = 15.sp, lineHeight = 22.sp),
    titleSmall = TextStyle(fontFamily = FontFamily.Default, fontWeight = FontWeight.SemiBold, fontSize = 13.5.sp, lineHeight = 19.sp),
    bodyLarge = TextStyle(fontFamily = FontFamily.Default, fontWeight = FontWeight.Normal, fontSize = 14.sp, lineHeight = 21.sp),
    bodyMedium = TextStyle(fontFamily = FontFamily.Default, fontWeight = FontWeight.Normal, fontSize = 13.sp, lineHeight = 19.sp),
    bodySmall = TextStyle(fontFamily = FontFamily.Default, fontWeight = FontWeight.Normal, fontSize = 12.sp, lineHeight = 17.sp),
    labelLarge = TextStyle(fontFamily = FontFamily.Default, fontWeight = FontWeight.SemiBold, fontSize = 13.sp, lineHeight = 18.sp),
    labelMedium = TextStyle(fontFamily = FontFamily.Default, fontWeight = FontWeight.Medium, fontSize = 11.5.sp, lineHeight = 16.sp),
    labelSmall = TextStyle(fontFamily = FontFamily.Default, fontWeight = FontWeight.Medium, fontSize = 10.5.sp, lineHeight = 14.sp),
)

@OptIn(ExperimentalMaterial3ExpressiveApi::class)
@Composable
fun WZExpressiveTheme(
    themeMode: String,
    seedColor: String,
    content: @Composable () -> Unit
) {
    val sysDark = isSystemInDarkTheme()
    val useDark = when (themeMode) {
        "light" -> false
        "system" -> sysDark
        else -> true
    }
    val scheme = remember(seedColor, useDark) { buildExpressiveColorScheme(seedColor, useDark) }

    MaterialExpressiveTheme(
        colorScheme = scheme,
        motionScheme = MotionScheme.expressive(),
        shapes = ExpressiveShapes,
        typography = ExpressiveTypography,
        content = content
    )
}
