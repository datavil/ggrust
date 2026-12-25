//! `scale_color_dusk()` / `scale_fill_dusk()`: ggrust's own palettes, built on an
//! orange and blue pair (in neither lets-plot nor ggplot2).
//!
//! `distinct` and `rich` are categorical lists: category `i` takes color `i`, and
//! more categories than colors are an error (colors are never repeated or made up).
//! Continuous data is quantized like `scale_*_manual()`. `blue`, `orange` and
//! `diverging` are LAB gradients, spread evenly over categories on discrete data;
//! `diverging` centers on `midpoint` as ggplot2 `rescale_mid` does.
//!
//! `distinct` is a greedy maximin choice: after the orange and blue, each color is
//! the sRGB candidate (OKLCH lightness 0.435 to 0.775, chroma >= 0.1, contrast on
//! white >= 2) farthest from its nearest earlier color, measured in OKLab for
//! normal, protan and deutan vision (Machado 2009) against targets of 15, 8 and 8.

use super::gradient::{gradient_color, index_domain};
use super::manual::{cycle, quantize};
use super::{Level, StyleMapper};
use crate::data::ContinuousColumn;
use crate::scene::{Color, PerItem};
use crate::style::{StyleValues, ValueKind};

const fn hex(value: u32) -> Color {
    Color::rgb((value >> 16) as u8, (value >> 8) as u8, value as u8)
}

const DISTINCT: [Color; 30] = [
    hex(0xef6505),
    hex(0x0161bd),
    hex(0x11cdb4),
    hex(0xc67eff),
    hex(0x970056),
    hex(0x815b04),
    hex(0x048e81),
    hex(0xc6b804),
    hex(0xe8519f),
    hex(0x7f5690),
    hex(0x7766f1),
    hex(0x6396ce),
    hex(0xb84c51),
    hex(0xed9c8c),
    hex(0x04a322),
    hex(0x7b159a),
    hex(0xa7adf3),
    hex(0x7fab5a),
    hex(0x883324),
    hex(0x1a763f),
    hex(0xa362c7),
    hex(0x3d38bd),
    hex(0x03b2c5),
    hex(0xbe1b67),
    hex(0xde809e),
    hex(0x584583),
    hex(0xc17561),
    hex(0x46c865),
    hex(0xe891dc),
    hex(0x943ca7),
];

const RICH: [Color; 8] = [
    hex(0xef6505),
    hex(0x0161bd),
    hex(0x06bfa8),
    hex(0x872678),
    hex(0xe2a520),
    hex(0x4fa6e9),
    hex(0xcc243d),
    hex(0x2f7434),
];

/// Even steps of OKLCH lightness at one hue, light to dark.
const BLUE: [Color; 6] = [
    hex(0xb3d4ff),
    hex(0x73affb),
    hex(0x2f88f0),
    hex(0x0364c3),
    hex(0x024589),
    hex(0x012854),
];

const ORANGE: [Color; 6] = [
    hex(0xffcab3),
    hex(0xfe925f),
    hex(0xe76105),
    hex(0xb34901),
    hex(0x813302),
    hex(0x531e00),
];

/// Blue arm, off-white middle, orange arm.
const DIVERGING: [Color; 7] = [
    hex(0x003670),
    hex(0x0161bd),
    hex(0x7aaeef),
    hex(0xefece6),
    hex(0xf9a782),
    hex(0xef6505),
    hex(0x892d01),
];

/// A dusk palette name.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum DuskPalette {
    /// Categorical, as far apart as possible (30 colors).
    Distinct,
    /// Categorical, hand-picked (8 colors).
    Rich,
    /// Sequential blue.
    Blue,
    /// Sequential orange.
    Orange,
    /// Blue to orange through off-white.
    Diverging,
}

impl DuskPalette {
    /// Every name, the default first.
    pub const NAMES: [&'static str; 5] = ["distinct", "rich", "blue", "orange", "diverging"];

    /// The palette called `name`.
    pub fn parse(name: &str) -> Option<Self> {
        let all = [
            Self::Distinct,
            Self::Rich,
            Self::Blue,
            Self::Orange,
            Self::Diverging,
        ];
        let index = Self::NAMES
            .iter()
            .position(|candidate| *candidate == name)?;
        Some(all[index])
    }

    /// Its colors: the whole list, or the stops of the gradient.
    pub fn colors(self) -> &'static [Color] {
        match self {
            Self::Distinct => &DISTINCT,
            Self::Rich => &RICH,
            Self::Blue => &BLUE,
            Self::Orange => &ORANGE,
            Self::Diverging => &DIVERGING,
        }
    }

    /// Whether it is a list of colors for categories, not a gradient.
    pub fn is_categorical(self) -> bool {
        matches!(self, Self::Distinct | Self::Rich)
    }
}

/// A dusk palette with its options.
#[derive(Debug, Clone, PartialEq)]
pub struct DuskMapper {
    /// The palette.
    pub palette: DuskPalette,
    /// Value (transformed units) of the middle color of `diverging`.
    pub midpoint: f64,
    /// Set when the midpoint is outside the scale's transform; only numbers
    /// need it, so discrete data ignores it.
    pub midpoint_error: Option<String>,
    /// Color of missing and out-of-domain values.
    pub na: Color,
}

impl DuskMapper {
    /// The gradient color of `value` over `domain`; outside is NA.
    fn gradient(&self, domain: (f64, f64), value: f64) -> Color {
        let colors = self.palette.colors();
        if self.palette != DuskPalette::Diverging {
            return gradient_color(colors, domain, value, self.na, 1.0);
        }
        if !value.is_finite() || value < domain.0 || value > domain.1 {
            return self.na;
        }
        // ggplot2 `rescale_mid`: equal distances from the midpoint get equally
        // strong colors; the farther end of the domain reaches the end color.
        let reach = (domain.0 - self.midpoint)
            .abs()
            .max((domain.1 - self.midpoint).abs());
        let position = if reach > 0.0 {
            (0.5 + (value - self.midpoint) / reach / 2.0).clamp(0.0, 1.0)
        } else {
            0.5
        };
        gradient_color(colors, (0.0, 1.0), position, self.na, 1.0)
    }
}

impl StyleMapper for DuskMapper {
    fn name(&self) -> &'static str {
        "color_dusk"
    }

    fn value_kind(&self) -> ValueKind {
        ValueKind::Color
    }

    fn map_continuous(&self, column: &ContinuousColumn, domain: (f64, f64)) -> StyleValues {
        let colors = if self.palette.is_categorical() {
            quantize(self.palette.colors(), self.na, column, domain)
        } else {
            (0..column.len())
                .map(|row| {
                    column
                        .get(row)
                        .map_or(self.na, |value| self.gradient(domain, value))
                })
                .collect()
        };
        StyleValues::Colors(PerItem::Varying(colors))
    }

    fn map_discrete(&self, indices: &[Option<usize>], level_count: usize) -> StyleValues {
        let colors = if self.palette.is_categorical() {
            cycle(self.palette.colors(), self.na, indices)
        } else {
            // Categories spread evenly over the ramp; the midpoint is for numbers.
            let domain = index_domain(level_count);
            let ramp = self.palette.colors();
            indices
                .iter()
                .map(|index| {
                    index.map_or(self.na, |index| {
                        gradient_color(ramp, domain, index as f64, self.na, 1.0)
                    })
                })
                .collect()
        };
        StyleValues::Colors(PerItem::Varying(colors))
    }

    fn continuous_error(&self) -> Option<&str> {
        self.midpoint_error.as_deref()
    }

    fn map_levels(
        &self,
        indices: &[Option<usize>],
        levels: &[Level],
    ) -> std::result::Result<StyleValues, String> {
        let size = self.palette.colors().len();
        if self.palette.is_categorical() && levels.len() > size {
            let fix = if self.palette == DuskPalette::Rich && levels.len() <= DISTINCT.len() {
                "use palette \"distinct\" (30 colors)"
            } else {
                "group rare categories into one such as \"Other\", facet the plot, or use \
                 scale_*_manual()"
            };
            return Err(format!(
                "the dusk palette \"{}\" has {size} colors but the scale has {} categories; {fix}",
                DuskPalette::NAMES[usize::from(self.palette == DuskPalette::Rich)],
                levels.len()
            ));
        }
        Ok(self.map_discrete(indices, levels.len()))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn mapper(palette: DuskPalette, midpoint: f64) -> DuskMapper {
        DuskMapper {
            palette,
            midpoint,
            midpoint_error: None,
            na: Color::rgb(1, 2, 3),
        }
    }

    #[test]
    fn categorical_colors_are_unique_and_share_the_anchors() {
        for palette in [DuskPalette::Distinct, DuskPalette::Rich] {
            let colors = palette.colors();
            assert_eq!(colors[..2], [hex(0xef6505), hex(0x0161bd)]);
            for (index, color) in colors.iter().enumerate() {
                assert!(!colors[..index].contains(color), "{palette:?} {index}");
            }
        }
    }

    #[test]
    fn diverging_centers_on_the_midpoint() {
        let diverging = mapper(DuskPalette::Diverging, 0.0);
        assert_eq!(diverging.gradient((-1.0, 3.0), 0.0), DIVERGING[3]);
        assert_eq!(diverging.gradient((-1.0, 3.0), 3.0), DIVERGING[6]);
        // -1 is a third of the reach: one stop below the middle.
        assert_eq!(diverging.gradient((-1.0, 3.0), -1.0), DIVERGING[2]);
        assert_eq!(diverging.gradient((-1.0, 3.0), 4.0), diverging.na);
        // A midpoint outside the data uses one arm only.
        let above = mapper(DuskPalette::Diverging, 10.0);
        assert_eq!(above.gradient((4.0, 7.0), 4.0), DIVERGING[0]);
        // Zero reach (one value, on the midpoint) is the middle color.
        assert_eq!(diverging.gradient((0.0, 0.0), 0.0), DIVERGING[3]);
    }

    #[test]
    fn too_many_categories_name_the_way_out() {
        let levels: Vec<Level> = (0..9)
            .map(|value| Level::number(f64::from(value)))
            .collect();
        let error = mapper(DuskPalette::Rich, 0.0)
            .map_levels(&[], &levels)
            .unwrap_err();
        assert!(error.contains("\"rich\" has 8 colors") && error.contains("\"distinct\""));
        assert!(
            mapper(DuskPalette::Distinct, 0.0)
                .map_levels(&[], &levels)
                .is_ok()
        );
        let many: Vec<Level> = (0..31)
            .map(|value| Level::number(f64::from(value)))
            .collect();
        let error = mapper(DuskPalette::Distinct, 0.0)
            .map_levels(&[], &many)
            .unwrap_err();
        assert!(error.contains("\"distinct\" has 30 colors") && error.contains("Other"));
    }
}
