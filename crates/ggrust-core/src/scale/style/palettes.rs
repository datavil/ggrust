//! Every named color palette the color and fill scales accept, for listing them to
//! users (Python `palettes()`).
//!
//! Names come from the tables the scales look names up in, and colors from the
//! scales' own mappers, so nothing is written down twice. Not here: palettes made
//! from parameters (hue, grey, gradients) and matplotlib's color maps, which the
//! Python side reads from matplotlib.

use super::brewer::{BrewerMapper, Overflow, PaletteChoice, PaletteType, all_schemes};
use super::color::NA_COLOR;
use super::colormap::{COLORMAPS, ColormapMapper};
use super::dusk::{DuskMapper, DuskPalette};
use super::ggsci::{FAMILIES, GgsciMapper};
use super::{StyleMapper, StyleValues};
use crate::scene::{Color, PerItem};

/// Colors listed for a gradient when no count is asked for (ColorBrewer's largest
/// sequential sets have as many).
const GRADIENT_COLORS: usize = 9;

/// One palette a scale accepts by name.
#[derive(Debug, Clone, PartialEq)]
pub struct NamedPalette {
    /// The scale it belongs to: `npg` for `scale_color_npg()` and `scale_fill_npg()`.
    pub scale: &'static str,
    /// The name the scale takes.
    pub name: &'static str,
    /// What the colors are for.
    pub kind: PaletteType,
    /// How many colors it is made of; `None` for a gradient.
    pub size: Option<usize>,
    /// The colors the scale gives to the categories asked for.
    pub colors: Vec<Color>,
}

impl NamedPalette {
    fn new(
        scale: &'static str,
        name: &'static str,
        kind: PaletteType,
        size: Option<usize>,
        count: Option<usize>,
        mapper: &dyn StyleMapper,
    ) -> Self {
        let count = count.or(size).unwrap_or(GRADIENT_COLORS);
        let indices: Vec<Option<usize>> = (0..count).map(Some).collect();
        let colors = match mapper.map_discrete(&indices, count) {
            StyleValues::Colors(PerItem::Varying(colors)) => colors,
            StyleValues::Colors(PerItem::Uniform(color)) => vec![color; count],
            _ => Vec::new(),
        };
        NamedPalette {
            scale,
            name,
            kind,
            size,
            colors,
        }
    }
}

/// Every named palette, with the colors its scale gives to `count` categories.
/// `None`: all the colors of a palette with a size, 9 of a gradient. The
/// categorical dusk palettes refuse more categories than they have colors, so they
/// never list more.
pub fn named_palettes(count: Option<usize>) -> Vec<NamedPalette> {
    let brewer = all_schemes().map(|scheme| {
        let mapper = BrewerMapper {
            kind: None,
            palette: PaletteChoice::Named(scheme),
            reversed: false,
            overflow: Overflow::Auto,
            na: NA_COLOR,
        };
        let size = Some(scheme.max_colors());
        NamedPalette::new("brewer", scheme.name, scheme.kind, size, count, &mapper)
    });
    let viridis = COLORMAPS.into_iter().map(|(name, _, table)| {
        let mapper = ColormapMapper {
            table,
            opacity: 1.0,
            range: (0.0, 1.0),
            reversed: false,
            na: NA_COLOR,
        };
        let kind = PaletteType::Sequential;
        NamedPalette::new("viridis", name, kind, None, count, &mapper)
    });
    let ggsci = FAMILIES.iter().flat_map(|family| {
        family.palettes.iter().map(|palette| {
            let mapper = GgsciMapper::new(family.kind, palette, 1.0, Overflow::Auto, NA_COLOR);
            let size = Some(palette.colors.len());
            let kind = PaletteType::Qualitative;
            NamedPalette::new(family.name, palette.name, kind, size, count, &mapper)
        })
    });
    let dusk = DuskPalette::NAMES.into_iter().filter_map(|name| {
        let palette = DuskPalette::parse(name)?;
        let kind = match palette {
            DuskPalette::Distinct | DuskPalette::Rich => PaletteType::Qualitative,
            DuskPalette::Blue | DuskPalette::Orange => PaletteType::Sequential,
            DuskPalette::Diverging => PaletteType::Diverging,
        };
        let size = palette.is_categorical().then(|| palette.colors().len());
        let count = match (count, size) {
            (Some(count), Some(size)) => Some(count.min(size)),
            _ => count,
        };
        let mapper = DuskMapper {
            palette,
            midpoint: 0.0,
            midpoint_error: None,
            na: NA_COLOR,
        };
        Some(NamedPalette::new("dusk", name, kind, size, count, &mapper))
    });
    brewer.chain(viridis).chain(ggsci).chain(dusk).collect()
}

#[cfg(test)]
mod tests {
    use super::super::COLORMAP_NAMES;
    use super::*;

    fn find(scale: &str, name: &str, count: Option<usize>) -> NamedPalette {
        named_palettes(count)
            .into_iter()
            .find(|palette| palette.scale == scale && palette.name == name)
            .unwrap()
    }

    /// The error message for an unknown color map is written by hand.
    #[test]
    fn the_color_map_message_names_every_map() {
        let mut full = crate::suggest::quoted(COLORMAP_NAMES);
        full.retain(|name| name.len() > 1);
        assert_eq!(full, COLORMAPS.map(|(name, _, _)| name));
    }

    /// The tables a palette can be added to, read from their source files: every
    /// `name:` in them must be listed.
    #[test]
    fn every_palette_in_the_data_files_is_listed() {
        let listed = named_palettes(None);
        let count = |source: &str| source.matches("name: \"").count();
        let brewer = listed.iter().filter(|palette| palette.scale == "brewer");
        assert_eq!(brewer.count(), count(include_str!("brewer_data.rs")));
        let ggsci = listed
            .iter()
            .filter(|palette| !["brewer", "viridis", "dusk"].contains(&palette.scale));
        assert_eq!(
            ggsci.count() + FAMILIES.len(),
            count(include_str!("ggsci_data.rs"))
        );
        let maps = listed.iter().filter(|palette| palette.scale == "viridis");
        let tables = include_str!("colormap_data.rs").matches("[[u8; 3]; ");
        assert_eq!(maps.count(), tables.count());
        // One `Self::X => &COLORS` arm per dusk palette.
        let dusk = listed.iter().filter(|palette| palette.scale == "dusk");
        let arms = include_str!("dusk.rs").matches(" => &").count();
        assert_eq!(dusk.count(), arms);
    }

    #[test]
    fn colors_are_the_requested_count_in_palette_order() {
        assert_eq!(find("brewer", "Set2", None).colors.len(), 8);
        assert_eq!(find("viridis", "magma", None).colors.len(), GRADIENT_COLORS);
        for palette in named_palettes(Some(40)) {
            let expected = match (palette.scale, palette.size) {
                ("dusk", Some(size)) => size,
                _ => 40,
            };
            assert_eq!(palette.colors.len(), expected, "{palette:?}");
        }
        for palette in named_palettes(Some(1)) {
            assert_eq!(palette.colors.len(), 1, "{palette:?}");
        }
        let viridis = find("viridis", "viridis", Some(3)).colors;
        assert_eq!(viridis[0], Color::from_hex("#440154").unwrap());
        assert_eq!(viridis[2], Color::from_hex("#fde725").unwrap());
        let npg = find("npg", "nrc", Some(2)).colors;
        assert_eq!(npg[1], Color::from_hex("#4DBBD5").unwrap());
    }

    /// Only ggsci's `igv` list repeats colors (`#CC9900` and `#99CC00`, twice each).
    #[test]
    fn a_sized_palette_repeats_no_color() {
        let listed = named_palettes(None);
        for palette in listed.iter().filter(|palette| palette.size.is_some()) {
            let mut colors = palette.colors.clone();
            colors.sort_by_key(|color| (color.red, color.green, color.blue));
            colors.dedup();
            let repeated = palette.colors.len() - colors.len();
            let expected = if palette.scale == "igv" && palette.name == "default" {
                2
            } else {
                0
            };
            assert_eq!(repeated, expected, "{palette:?}");
        }
    }
}
