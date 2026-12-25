//! Discrete position scale: categories placed at 0, 1, 2, ... (lets-plot
//! `DiscreteScale` + `DiscreteTransform`).
//!
//! Levels are joined across layers in order of first appearance; `limits` replace
//! (and order) them, `reverse` flips them. Numbers on a discrete axis pass through
//! unchanged, as in lets-plot (e.g. a constant x). Mapping a position is O(1): it
//! runs once per data point.

use std::collections::{HashMap, HashSet};

use super::ScaleBreaks;
use super::format::{Label, cut_label};
use super::label_pattern::{LabelPattern, PatternValue};
use crate::data::{ContinuousColumn, DiscreteColumn};

/// Discrete position scale.
#[derive(Debug, Clone, PartialEq)]
pub struct DiscretePositionScale {
    levels: Vec<String>,
    known: HashSet<String>,
    /// Numbers seen on this axis (they pass through unchanged).
    numeric_range: Option<(f64, f64)>,
    /// `scale_*_discrete(limits=[...])` without repeats: the categories shown.
    limits: Option<Vec<String>>,
    /// Reverse the category order.
    pub reverse: bool,
    /// Fraction of the domain width added on each side (lets-plot: 0).
    pub multiplicative_expand: f64,
    /// Units (categories) added on each side (lets-plot: 0.2).
    pub additive_expand: f64,
    /// `breaks=[...]` without repeats (see [`Self::set_breaks`]).
    break_levels: Option<Vec<String>>,
    /// Breaks that are not trained levels: they take axis slots of their own.
    extra_breaks: usize,
    /// `labels=[...]`, aligned with `breaks` (or the categories); missing ones are
    /// empty.
    pub labels: Option<Vec<String>>,
    /// `format=...` for the category names.
    pub format: Option<LabelPattern>,
    /// `lablim=...`: labels longer than this many characters are cut (lets-plot).
    pub label_limit: Option<usize>,
    /// `coord_*(xlim=...)` in positions (category 0, 1, ...): replaces that side
    /// of the expanded domain.
    pub coord_limits: [Option<f64>; 2],
    /// `scale_*_dendro()`: the tree drawn beside the axis (it set the limits).
    pub dendrogram: Option<std::sync::Arc<crate::layout::dendrogram::AxisDendrogram>>,
    /// Sides of the panel the axis is drawn on (`position=`).
    pub sides: super::position::AxisSides,
    /// Whether `position=` was given, so a side band can tell an explicit
    /// default side from no position at all.
    pub sides_explicit: bool,
    /// `guide_axis_mark()`: the labels are spread with links to their breaks.
    pub mark: Option<crate::layout::axis_mark::AxisMark>,
    /// `guide_axis_nested()`: brackets over groups of categories.
    pub nested: Option<std::sync::Arc<crate::layout::axis_nested::AxisNested>>,
    /// `guide_axis(cap=)`: ends of the axis line cut back to the outermost breaks.
    pub cap: crate::layout::axis_cap::AxisCap,
}

impl Default for DiscretePositionScale {
    fn default() -> Self {
        DiscretePositionScale {
            levels: Vec::new(),
            known: HashSet::new(),
            numeric_range: None,
            limits: None,
            reverse: false,
            multiplicative_expand: 0.0,
            additive_expand: 0.2,
            break_levels: None,
            extra_breaks: 0,
            labels: None,
            format: None,
            label_limit: None,
            coord_limits: [None, None],
            dendrogram: None,
            sides: Default::default(),
            sides_explicit: false,
            mark: None,
            nested: None,
            cap: Default::default(),
        }
    }
}

impl DiscretePositionScale {
    /// The scale as its axis draws it, for comparing axes (`gggrid(axes=)`):
    /// without the lookup set of known levels, whose `Debug` order is random.
    pub fn axis_identity(&self) -> DiscretePositionScale {
        DiscretePositionScale {
            known: std::collections::HashSet::new(),
            ..self.clone()
        }
    }

    /// Show only these categories, in this order (repeats ignored). An empty list
    /// means no limits, as in lets-plot.
    pub fn set_limits(&mut self, limits: Vec<String>) {
        let mut seen = HashSet::new();
        let unique: Vec<String> = limits
            .into_iter()
            .filter(|limit| seen.insert(limit.clone()))
            .collect();
        self.limits = (!unique.is_empty()).then_some(unique);
    }

    /// The trained categories in their data order (before limits, breaks and
    /// `reverse`).
    pub fn trained_levels(&self) -> &[String] {
        &self.levels
    }

    /// Whether `limits=[...]` fix the categories.
    pub fn has_limits(&self) -> bool {
        self.limits.is_some()
    }

    /// Add the levels of a column that are not known yet, keeping their order.
    pub fn train_levels(&mut self, levels: &[String]) {
        for level in levels {
            if self.known.insert(level.clone()) {
                self.levels.push(level.clone());
            }
        }
        self.count_extra_breaks();
    }

    /// The scale with only the trained levels in `used`, in their order (a free
    /// facet axis: each panel shows its own categories).
    pub fn restricted_to(&self, used: &std::collections::BTreeSet<String>) -> Self {
        let mut scale = self.clone();
        scale.levels.retain(|level| used.contains(level));
        scale.known = scale.levels.iter().cloned().collect();
        scale.count_extra_breaks();
        scale
    }

    /// `breaks=[...]` (repeats ignored): only these categories get a tick and a
    /// label. Without `limits` they also lead the axis, as in lets-plot: the breaks
    /// in their order (a break without data takes a slot too), then the other
    /// categories.
    pub fn set_breaks(&mut self, breaks: Vec<String>) {
        let mut seen = HashSet::new();
        self.break_levels = Some(
            breaks
                .into_iter()
                .filter(|level| seen.insert(level.clone()))
                .collect(),
        );
        self.count_extra_breaks();
    }

    fn count_extra_breaks(&mut self) {
        self.extra_breaks = self.break_levels.as_ref().map_or(0, |breaks| {
            breaks
                .iter()
                .filter(|level| !self.known.contains(*level))
                .count()
        });
    }

    /// Widen the numeric range to include every finite value of `column`.
    pub fn train_numbers(&mut self, column: &ContinuousColumn) {
        for row in 0..column.len() {
            if let Some(value) = column.get(row).filter(|value| value.is_finite()) {
                self.numeric_range = Some(match self.numeric_range {
                    Some((low, high)) => (low.min(value), high.max(value)),
                    None => (value, value),
                });
            }
        }
    }

    /// Whether any categories are shown (trained or from limits).
    pub fn has_levels(&self) -> bool {
        self.level_count() > 0
    }

    /// Number of categories shown.
    fn level_count(&self) -> usize {
        self.limits
            .as_ref()
            .map_or(self.levels.len() + self.extra_breaks, Vec::len)
    }

    /// Categories shown on the axis, in axis order (position 0 first).
    pub fn effective_levels(&self) -> Vec<&str> {
        let mut levels: Vec<&str> = match (&self.limits, &self.break_levels) {
            (Some(limits), _) => limits.iter().map(String::as_str).collect(),
            (None, Some(breaks)) => {
                let leading: HashSet<&str> = breaks.iter().map(String::as_str).collect();
                breaks
                    .iter()
                    .map(String::as_str)
                    .chain(
                        self.levels
                            .iter()
                            .map(String::as_str)
                            .filter(|level| !leading.contains(level)),
                    )
                    .collect()
            }
            (None, None) => self.levels.iter().map(String::as_str).collect(),
        };
        if self.reverse {
            levels.reverse();
        }
        levels
    }

    /// Positions of a discrete column: each category's index on the axis, or
    /// missing when the category is not shown (outside `limits`).
    pub fn positions(&self, column: &DiscreteColumn) -> ContinuousColumn {
        let index_by_level: HashMap<&str, usize> = self
            .effective_levels()
            .into_iter()
            .enumerate()
            .map(|(index, level)| (level, index))
            .collect();
        let index_by_code: Vec<Option<f64>> = column
            .levels()
            .iter()
            .map(|level| {
                index_by_level
                    .get(level.as_str())
                    .map(|index| *index as f64)
            })
            .collect();
        ContinuousColumn::from_options(
            (0..column.len())
                .map(|row| {
                    column
                        .code(row)
                        .and_then(|code| index_by_code[code as usize])
                })
                .collect(),
        )
    }

    /// Domain after expansion (in position units), like lets-plot: categories span
    /// 0..n-1 joined with any numbers, plus the expansion; zero-width widens to +/- 0.5.
    ///
    /// Coord limits then replace their sides exactly.
    pub fn expanded_domain(&self) -> (f64, f64) {
        let (low, high) = self.scale_domain();
        let [coord_low, coord_high] = self.coord_limits;
        if coord_low.is_none() && coord_high.is_none() {
            return (low, high);
        }
        let (low, high) = (coord_low.unwrap_or(low), coord_high.unwrap_or(high));
        let (low, high) = (low.min(high), low.max(high));
        if high - low < 1e-50 {
            return (low - 0.5, low + 0.5);
        }
        (low, high)
    }

    /// The scale's own expanded domain, without coord limits.
    pub fn own_domain(&self) -> (f64, f64) {
        self.scale_domain()
    }

    /// The scale's own expanded domain (without coord limits).
    fn scale_domain(&self) -> (f64, f64) {
        let count = self.level_count();
        let categories = (count > 0).then(|| (0.0, (count - 1) as f64));
        let range = match (categories, self.numeric_range) {
            (Some((low, high)), Some((number_low, number_high))) => {
                (low.min(number_low), high.max(number_high))
            }
            (Some(range), None) | (None, Some(range)) => range,
            (None, None) => return (-0.5, 0.5),
        };
        let padding = self.additive_expand + (range.1 - range.0) * self.multiplicative_expand;
        let (low, high) = (range.0 - padding, range.1 + padding);
        if high - low < 1e-50 {
            return (low - 0.5, low + 0.5);
        }
        (low, high)
    }

    /// Map a position to 0..1 across the panel. -inf / +inf go to the panel
    /// edges (0 / 1, ggplot2); NaN gives NaN.
    pub fn map(&self, value: f64) -> f64 {
        if let Some(edge) = super::continuous::infinite_edge(value) {
            return edge;
        }
        let (low, high) = self.expanded_domain();
        (value - low) / (high - low)
    }

    /// One break per shown category (lets-plot `DiscreteScale.createScaleBreaks`),
    /// only those in `breaks` when given. Labels come from `labels`, aligned with
    /// `breaks` or else with the categories in axis order (missing ones are empty),
    /// otherwise from `format` or the category name.
    pub fn breaks(&self) -> ScaleBreaks {
        let levels = self.effective_levels();
        let mut breaks = ScaleBreaks {
            positions: Vec::new(),
            labels: Vec::new(),
        };
        // Categories outside the domain (zoomed out by coord limits) get no break.
        let (low, high) = self.expanded_domain();
        let tolerance = (high - low) * 1e-9;
        for (position, &level) in levels.iter().enumerate() {
            if !(low - tolerance..=high + tolerance).contains(&(position as f64)) {
                continue;
            }
            let label_index = match &self.break_levels {
                Some(break_levels) => match break_levels.iter().position(|known| known == level) {
                    Some(index) => index,
                    None => continue,
                },
                None => position,
            };
            let label = match (&self.labels, &self.format) {
                (Some(labels), _) => {
                    Label::plain(labels.get(label_index).cloned().unwrap_or_default())
                }
                (None, Some(format)) => format.format(PatternValue::Text(level)),
                (None, None) => Label::plain(level),
            };
            breaks.positions.push(position as f64);
            breaks.labels.push(cut_label(label, self.label_limit));
        }
        breaks
    }
}

#[cfg(test)]
mod tests {
    use std::sync::Arc;

    use arrow_array::{ArrayRef, RecordBatch, StringArray};

    use super::*;
    use crate::data::{Column, DataFrame};

    fn discrete(values: Vec<Option<&str>>) -> DiscreteColumn {
        let array: ArrayRef = Arc::new(StringArray::from(values));
        let batch = RecordBatch::try_from_iter([("value", array)]).unwrap();
        match DataFrame::new(batch.schema(), vec![batch])
            .unwrap()
            .column("value")
            .unwrap()
        {
            Column::Discrete(column) => column,
            Column::Continuous(_) => panic!("expected a discrete column"),
        }
    }

    fn texts(breaks: &ScaleBreaks) -> Vec<String> {
        breaks.labels.iter().map(Label::to_string).collect()
    }

    #[test]
    fn infinite_positions_map_to_the_panel_edges() {
        let scale = DiscretePositionScale::default();
        assert_eq!(scale.map(f64::NEG_INFINITY), 0.0);
        assert_eq!(scale.map(f64::INFINITY), 1.0);
        assert!(scale.map(f64::NAN).is_nan());
    }

    #[test]
    fn levels_join_in_first_appearance_and_expand_by_a_fifth() {
        let mut scale = DiscretePositionScale::default();
        let first = discrete(vec![Some("b"), Some("a"), Some("b")]);
        let second = discrete(vec![Some("c"), Some("a")]);
        scale.train_levels(first.levels());
        scale.train_levels(second.levels());
        assert_eq!(scale.effective_levels(), ["b", "a", "c"]);
        assert_eq!(scale.expanded_domain(), (-0.2, 2.2));
        let positions = scale.positions(&second);
        assert_eq!((positions.get(0), positions.get(1)), (Some(2.0), Some(1.0)));
        assert_eq!(texts(&scale.breaks()), ["b", "a", "c"]);
        assert_eq!(scale.breaks().positions, [0.0, 1.0, 2.0]);
    }

    #[test]
    fn limits_order_and_drop_categories_and_reverse_flips() {
        let column = discrete(vec![Some("b"), Some("a"), None, Some("c")]);
        let mut scale = DiscretePositionScale::default();
        scale.set_limits(vec!["c".into(), "b".into(), "c".into()]);
        scale.train_levels(column.levels());
        assert_eq!(scale.effective_levels(), ["c", "b"]);
        let positions = scale.positions(&column);
        assert_eq!(
            (0..4).map(|row| positions.get(row)).collect::<Vec<_>>(),
            [Some(1.0), None, None, Some(0.0)]
        );
        scale.reverse = true;
        assert_eq!(scale.effective_levels(), ["b", "c"]);
        // An empty list is no limits (lets-plot).
        scale.set_limits(Vec::new());
        assert_eq!(scale.effective_levels(), ["c", "a", "b"]);
    }

    #[test]
    fn numbers_pass_through_and_widen_the_domain() {
        let mut scale = DiscretePositionScale::default();
        scale.train_levels(&["a".to_owned()]);
        assert_eq!(scale.expanded_domain(), (-0.2, 0.2));
        scale.train_numbers(&ContinuousColumn::from_values(vec![3.0]));
        assert_eq!(scale.expanded_domain(), (-0.2, 3.2));
        assert_eq!(
            DiscretePositionScale::default().expanded_domain(),
            (-0.5, 0.5)
        );
    }
}
