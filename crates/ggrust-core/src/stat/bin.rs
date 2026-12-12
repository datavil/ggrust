//! `stat="bin"`: counts of x in equal-width bins (or between given `breaks`), as
//! lets-plot's `BinStat` / `BinStatUtil`.
//!
//! Bins are laid out once over the x range of every layer (scale limits replace
//! its ends), then filled per group.
//! Options: `bins` (default 30, clamped to 1..500), `binwidth`, `boundary` or
//! `center` (boundary wins), `breaks`, `threshold`; ggplot2's `closed` (which side
//! of a bin is closed; lets-plot's default is kept: equal bins `[low, high)`,
//! `breaks` bins `(low, high]`) and `pad` (an empty bin at each end).
//!
//! Computed: `..count..`, `..density..` (area 1), `..sumprop..`, `..sumpct..`.
//!
//! What it does not do: transform `breaks` given for a transformed axis (they are
//! used as given, in axis units), or round bins on a discrete axis.

use std::collections::HashMap;

use super::count::row_weight;
use super::groups::per_group;
use super::{Stat, StatContext};
use crate::data::{Computed, ContinuousColumn, LayerData, Variable};
use crate::parameters::Parameters;
use crate::spec::{Aesthetic, Value};
use crate::{Error, Result};

/// lets-plot `BinStat.DEF_BIN_COUNT`.
const DEFAULT_BIN_COUNT: f64 = 30.0;
/// lets-plot `BinStatUtil.MAX_BIN_COUNT`.
pub(super) const MAX_BIN_COUNT: usize = 500;

/// Counts x per bin.
pub struct BinStat;

impl Stat for BinStat {
    fn name(&self) -> &'static str {
        "bin"
    }

    fn parameters(&self) -> &'static [&'static str] {
        &[
            "bins",
            "binwidth",
            "center",
            "boundary",
            "breaks",
            "threshold",
            "closed",
            "pad",
        ]
    }

    fn aesthetics(&self) -> &'static [Aesthetic] {
        &[Aesthetic::X, Aesthetic::Weight]
    }

    fn required_aesthetics(&self) -> &'static [Aesthetic] {
        &[Aesthetic::X]
    }

    fn default_mapping(&self) -> &'static [(Aesthetic, Computed)] {
        &[(Aesthetic::Y, Computed::Count)]
    }

    fn compute(
        &self,
        data: LayerData,
        parameters: &Parameters,
        context: &StatContext,
    ) -> Result<LayerData> {
        let options = BinOptions::from_parameters(parameters)?;
        let breaks = breaks(parameters)?;
        let threshold = parameters.number("threshold")?;
        let closed = Closed::parse(parameters)?;
        let pad = parameters.boolean("pad")?.unwrap_or(false);
        let empty = ContinuousColumn::from_values(Vec::new());
        let x = data.continuous(Aesthetic::X).unwrap_or(&empty);
        let weight = data.continuous(Aesthetic::Weight);
        // Bins span every layer's x (lets-plot `overallXRange`); a stat run on its
        // own falls back to this layer's.
        let range = context.x_range.or_else(|| finite_range(x));
        per_group(&data, |rows| {
            let values: Vec<(f64, f64)> = rows
                .iter()
                .filter_map(|&row| {
                    let value = x.get(row).filter(|value| value.is_finite())?;
                    Some((value, row_weight(weight, row)))
                })
                .collect();
            // A layer without rows (e.g. in a facet panel) has no bins, as in lets-plot.
            let mut bins = if data.row_count() == 0 {
                Bins::default()
            } else if !breaks.is_empty() {
                bins_between_breaks(&values, &breaks, closed.unwrap_or(Closed::Right))
            } else if let Some(range) = range {
                let (count, width, start) = binning_parameters(range, &options);
                let closed = match closed {
                    // ggplot2: the first bin holds its lower edge, the data minimum.
                    Some(Closed::Right) => Closed::RightFrom(range.0),
                    _ => Closed::Left,
                };
                equal_bins_closed(&values, start, count, width, closed)
            } else {
                Bins::default()
            };
            if let Some(threshold) = threshold {
                bins.drop_below(threshold);
            }
            if pad {
                bins.pad();
            }
            Ok(bins.into_columns())
        })
    }
}

/// ggplot2 `closed`: the side of a bin that holds values on its edge.
#[derive(Debug, Clone, Copy, PartialEq)]
pub(super) enum Closed {
    /// `[low, high)`, the last bin closed on both sides.
    Left,
    /// `(low, high]`, the first bin closed on both sides.
    Right,
    /// `(low, high]` for equal bins, values at or below the data minimum (on the
    /// first data bin's lower edge) in the bin above that edge.
    RightFrom(f64),
}

impl Closed {
    /// `closed` from the layer: `"left"`, `"right"` or unset.
    fn parse(parameters: &Parameters) -> Result<Option<Closed>> {
        match parameters.string("closed")? {
            None => Ok(None),
            Some("left") => Ok(Some(Closed::Left)),
            Some("right") => Ok(Some(Closed::Right)),
            Some(other) => Err(Error::spec(
                parameters.path_of("closed"),
                format!(
                    "unknown closed '{other}'; expected 'left' or 'right'{}",
                    crate::suggest::did_you_mean(other, ["left", "right"])
                ),
            )),
        }
    }
}

/// `bins` and `binwidth`.
pub(super) struct BinOptions {
    count: usize,
    /// Positive, or `None`.
    width: Option<f64>,
    /// `boundary` or `center`, if given.
    anchor: Anchor,
}

#[derive(Clone, Copy)]
enum Anchor {
    None,
    Center(f64),
    Boundary(f64),
}

impl BinOptions {
    pub(super) fn from_parameters(parameters: &Parameters) -> Result<Self> {
        let count = parameters.number("bins")?.unwrap_or(DEFAULT_BIN_COUNT);
        // lets-plot reads `bins` as an integer and clamps it to 1..500.
        let count = (count.trunc().max(1.0) as usize).min(MAX_BIN_COUNT);
        let width = parameters.number("binwidth")?.filter(|width| *width > 0.0);
        let anchor = match (parameters.number("boundary")?, parameters.number("center")?) {
            (Some(boundary), _) => Anchor::Boundary(boundary),
            (None, Some(center)) => Anchor::Center(center),
            (None, None) => Anchor::None,
        };
        Ok(BinOptions {
            count,
            width,
            anchor,
        })
    }

    /// lets-plot `binCountAndWidth`.
    pub(super) fn count_and_width(&self, span: f64) -> (usize, f64) {
        match self.width {
            Some(width) => {
                let count = (span / width).min(MAX_BIN_COUNT as f64).ceil();
                (count.max(0.0) as usize, width)
            }
            None => (self.count, span / self.count as f64),
        }
    }
}

/// `breaks=[...]`: finite, distinct, sorted. Fewer than two breaks bin nothing.
fn breaks(parameters: &Parameters) -> Result<Vec<f64>> {
    let Some(value) = parameters.value("breaks") else {
        return Ok(Vec::new());
    };
    let Value::Array(items) = value else {
        return Err(Error::spec(
            parameters.path_of("breaks"),
            format!("expected a list of numbers, got {value}"),
        ));
    };
    let mut breaks = Vec::with_capacity(items.len());
    for item in items {
        match item {
            Value::Null => {}
            item => match item.as_f64() {
                Some(number) if number.is_finite() => breaks.push(number),
                Some(_) => {}
                None => {
                    return Err(Error::spec(
                        parameters.path_of("breaks"),
                        format!("expected numbers, got {item}"),
                    ));
                }
            },
        }
    }
    breaks.sort_by(f64::total_cmp);
    breaks.dedup();
    Ok(breaks)
}

pub(super) fn finite_range(column: &ContinuousColumn) -> Option<(f64, f64)> {
    (0..column.len())
        .filter_map(|row| column.get(row).filter(|value| value.is_finite()))
        .fold(None, |range, value| match range {
            None => Some((value, value)),
            Some((low, high)) => Some((f64::min(low, value), f64::max(high, value))),
        })
}

/// lets-plot `getBinningParameters`: (bin count, bin width, left edge of the first bin).
pub(super) fn binning_parameters(
    (low, high): (f64, f64),
    options: &BinOptions,
) -> (usize, f64, f64) {
    let mut start = low;
    let mut span = high - start;
    let (_, initial_width) = options.count_and_width(span);
    // Widen by 0.7 bin on each side to leave room for the anchor shift.
    let room = initial_width * 0.7;
    start -= room;
    span += room * 2.0;
    let (count, width) = options.count_and_width(span);
    if count == 1 || width == 0.0 {
        // One bin holds all the data wherever the anchor is, as ggplot2. Bins over
        // a single x value have no width to shift by (lets-plot: NaN, nothing drawn).
        return (count, width, start);
    }
    let (position, center) = match options.anchor {
        Anchor::None => return (count, width, start),
        Anchor::Center(position) => (position, true),
        Anchor::Boundary(position) => (position, false),
    };
    let mut smallest = if center { f64::MAX } else { position - start };
    for index in 0..count {
        let left = start + index as f64 * width;
        let delta = if center {
            position - (left + width / 2.0)
        } else {
            position - (left + width)
        };
        if delta.abs() < smallest.abs() {
            smallest = delta;
        }
    }
    // At most half a bin (Kotlin `%` is Rust `%`: the sign follows the dividend).
    // With two or three `bins` that can be more than the room left beside the data, and
    // lets-plot drops the values outside: stay just inside it (ggrust #4).
    // The margin covers rounding, also for data far from zero (timestamps).
    let margin = room * 1e-9 + 4.0 * f64::EPSILON * low.abs().max(high.abs());
    let room = (room - margin).max(0.0);
    let shift = smallest % (width / 2.0);
    start += if shift.abs() > room {
        room.copysign(shift)
    } else {
        shift
    };
    (count, width, start)
}

/// Bin centers and the computed variables of one group.
#[derive(Default)]
pub(super) struct Bins {
    pub(super) x: Vec<f64>,
    pub(super) count: Vec<f64>,
    pub(super) density: Vec<f64>,
    sum_proportion: Vec<f64>,
}

impl Bins {
    /// lets-plot `threshold`: bins at the ends with a count at or below it are
    /// dropped (counts NaN; centers too, except where that would leave fewer than
    /// two centers, which the bar width needs).
    fn drop_below(&mut self, threshold: f64) {
        let left: Vec<usize> = (0..self.count.len())
            .take_while(|&index| self.count[index] <= threshold)
            .collect();
        let right: Vec<usize> = (0..self.count.len())
            .rev()
            .take_while(|&index| self.count[index] <= threshold)
            .collect();
        let dropped: Vec<usize> = left.iter().chain(&right).copied().collect();
        for &index in &dropped {
            self.count[index] = f64::NAN;
            self.density[index] = f64::NAN;
            self.sum_proportion[index] = f64::NAN;
        }
        let without_center: Vec<usize> = if self.x.len() - dropped.len().min(self.x.len()) > 1 {
            dropped
        } else if !left.is_empty() {
            left[..left.len() - 1]
                .iter()
                .chain(&right)
                .copied()
                .collect()
        } else if !right.is_empty() {
            right[..right.len() - 1].to_vec()
        } else {
            Vec::new()
        };
        for index in without_center {
            self.x[index] = f64::NAN;
        }
    }

    /// ggplot2 `pad`: an empty bin before the first and after the last, as wide as
    /// its neighbour.
    fn pad(&mut self) {
        let finite: Vec<f64> = self.x.iter().copied().filter(|x| x.is_finite()).collect();
        let (Some(&first), Some(&last)) = (finite.first(), finite.last()) else {
            return;
        };
        // Neighbour widths from adjacent bins only (`threshold` may blank some).
        let steps: Vec<f64> = self
            .x
            .windows(2)
            .map(|pair| pair[1] - pair[0])
            .filter(|step| step.is_finite())
            .collect();
        let (before, after) = match (steps.first(), steps.last()) {
            (Some(&before), Some(&after)) => (before, after),
            _ => (1.0, 1.0),
        };
        self.x.insert(0, first - before);
        self.x.push(last + after);
        for column in [&mut self.count, &mut self.density, &mut self.sum_proportion] {
            column.insert(0, 0.0);
            column.push(0.0);
        }
    }

    fn into_columns(self) -> Vec<(Variable, Vec<f64>)> {
        let sum_percent = self
            .sum_proportion
            .iter()
            .map(|value| value * 100.0)
            .collect();
        vec![
            (Variable::Aesthetic(Aesthetic::X), self.x),
            (Variable::Computed(Computed::Count), self.count),
            (Variable::Computed(Computed::Density), self.density),
            (
                Variable::Computed(Computed::SumProportion),
                self.sum_proportion,
            ),
            (Variable::Computed(Computed::SumPercent), sum_percent),
        ]
    }
}

/// lets-plot `computeHistogramBins` over equal-width bins, `[low, high)`.
pub(super) fn equal_bins(values: &[(f64, f64)], start: f64, count: usize, width: f64) -> Bins {
    equal_bins_closed(values, start, count, width, Closed::Left)
}

/// [`equal_bins`] with the closed side of each bin (`Right`: `(low, high]`, a
/// value on the left edge of the first bin in it).
pub(super) fn equal_bins_closed(
    values: &[(f64, f64)],
    start: f64,
    count: usize,
    width: f64,
    closed: Closed,
) -> Bins {
    let density_factor = if width > 0.0 { 1.0 / width } else { 1.0 };
    let mut total = 0.0;
    let mut count_by_bin: HashMap<i64, f64> = HashMap::new();
    for &(value, weight) in values {
        total += weight;
        // Kotlin `toInt()`: NaN is 0, out of range saturates (as Rust `as`).
        let bin = match closed {
            Closed::Left => ((value - start) / width).floor() as i64,
            Closed::RightFrom(low) if value <= low => ((value - start) / width).floor() as i64,
            Closed::Right | Closed::RightFrom(_) => {
                (((value - start) / width).ceil() as i64 - 1).max(0)
            }
        };
        *count_by_bin.entry(bin).or_insert(0.0) += weight;
    }
    let mut bins = Bins::default();
    for index in 0..count {
        let count = count_by_bin.get(&(index as i64)).copied().unwrap_or(0.0);
        let proportion = count / total;
        bins.x.push(start + width / 2.0 + index as f64 * width);
        bins.count.push(count);
        bins.sum_proportion.push(proportion);
        bins.density.push(proportion * density_factor);
    }
    bins
}

/// The bin of `value` between sorted, distinct `breaks` (index of its lower
/// break), as lets-plot `bracketingIndicesOrNull`: bins are `(low, high]`, the
/// first one closed; `None` outside the breaks.
pub fn bracketing_index(breaks: &[f64], value: f64) -> Option<usize> {
    let first = *breaks.first()?;
    let below = breaks.partition_point(|edge| *edge < value);
    let upper = if below == 0 && value == first {
        1
    } else {
        below
    };
    (1..breaks.len()).contains(&upper).then(|| upper - 1)
}

/// lets-plot `computeHistogramBins` between `breaks` (sorted, distinct), with
/// bins as [`bracketing_index`] (`Closed::Right`), or `[low, high)` with the last
/// bin closed (`Closed::Left`).
fn bins_between_breaks(values: &[(f64, f64)], breaks: &[f64], closed: Closed) -> Bins {
    if breaks.len() < 2 {
        return Bins::default();
    }
    let (first, last) = (breaks[0], breaks[breaks.len() - 1]);
    let mut total = 0.0;
    let mut counts = vec![0.0; breaks.len() - 1];
    for &(value, weight) in values {
        if value < first || value > last {
            continue;
        }
        total += weight;
        let index = match closed {
            Closed::Right | Closed::RightFrom(_) => bracketing_index(breaks, value),
            Closed::Left => {
                let above = breaks.partition_point(|edge| *edge <= value);
                Some(above.clamp(1, breaks.len() - 1) - 1)
            }
        };
        if let Some(index) = index {
            counts[index] += weight;
        }
    }
    // Density is count / (n x width), as ggplot2: lets-plot leaves the width out,
    // which draws wide bins too tall (ggrust #3).
    let normalizing: f64 = counts.iter().map(|count| count.abs()).sum();
    let mut bins = Bins::default();
    for (count, edges) in counts.into_iter().zip(breaks.windows(2)) {
        let width = edges[1] - edges[0];
        bins.x.push(edges[0] + width / 2.0);
        bins.count.push(count);
        bins.density.push(count / (normalizing * width));
        bins.sum_proportion.push(count / total);
    }
    bins
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::data::Column;
    use crate::spec::Options;

    fn compute(values: &[f64], options: &str) -> LayerData {
        let mut data = LayerData::new(values.len());
        data.insert(
            Aesthetic::X,
            Column::Continuous(ContinuousColumn::from_values(values.to_vec())),
        )
        .unwrap();
        let options: Options = serde_json::from_str(options).unwrap();
        BinStat
            .compute(
                data,
                &Parameters::new(&options, "layers[0]"),
                &StatContext::default(),
            )
            .unwrap()
    }

    fn values(data: &LayerData, variable: impl Into<Variable>) -> Vec<f64> {
        let column = data.continuous(variable).unwrap();
        (0..column.len())
            .map(|row| column.get(row).unwrap_or(f64::NAN))
            .collect()
    }

    #[test]
    fn closed_moves_edge_values_and_pad_adds_empty_end_bins() {
        let breaks = r#""breaks": [0, 1, 2, 3]"#;
        let left = compute(
            &[0.0, 1.0, 2.0, 3.0],
            &format!(r#"{{{breaks}, "closed": "left"}}"#),
        );
        assert_eq!(values(&left, Computed::Count), [1.0, 1.0, 2.0]);
        let right = compute(&[0.0, 1.0, 2.0, 3.0], &format!("{{{breaks}}}"));
        assert_eq!(values(&right, Computed::Count), [2.0, 1.0, 1.0]);
        let equal = r#""binwidth": 1, "boundary": 0"#;
        let left = compute(&[1.0, 2.0, 2.0], &format!("{{{equal}}}"));
        let right = compute(
            &[1.0, 2.0, 2.0],
            &format!(r#"{{{equal}, "closed": "right"}}"#),
        );
        let count_at = |data: &LayerData, center: f64| {
            let x = values(data, Aesthetic::X);
            let index = x.iter().position(|x| (x - center).abs() < 1e-9).unwrap();
            values(data, Computed::Count)[index]
        };
        assert_eq!(count_at(&left, 2.5), 2.0);
        // ggplot2: the minimum (1) sits in the first bin, closed on both sides.
        assert_eq!(count_at(&right, 1.5), 3.0);
        let padded = compute(&[0.5, 1.5], &format!(r#"{{{breaks}, "pad": true}}"#));
        assert_eq!(values(&padded, Aesthetic::X), [-0.5, 0.5, 1.5, 2.5, 3.5]);
        assert_eq!(values(&padded, Computed::Count), [0.0, 1.0, 1.0, 0.0, 0.0]);
        let error = BinStat
            .compute(
                LayerData::new(0),
                &Parameters::new(
                    &serde_json::from_str(r#"{"closed": "rigth"}"#).unwrap(),
                    "layers[0]",
                ),
                &StatContext::default(),
            )
            .unwrap_err()
            .to_string();
        assert!(error.contains("did you mean 'right'"), "{error}");
    }

    #[test]
    fn five_bins_match_lets_plot() {
        // Measured on lets-plot: bins=5 on 1..7.5 widen the range by 0.7 x 1.3 per side.
        let data = compute(&[1.0, 2.5, 3.0, 4.2, 4.9, 7.5], r#"{"bins": 5}"#);
        assert_eq!(values(&data, Computed::Count), [1.0, 2.0, 2.0, 0.0, 1.0]);
        let x = values(&data, Aesthetic::X);
        let width = (6.5 + 1.3 * 1.4) / 5.0;
        assert!(
            (x[0] - (1.0 - 1.3 * 0.7 + width / 2.0)).abs() < 1e-12,
            "{x:?}"
        );
        let density: f64 = values(&data, Computed::Density).iter().sum::<f64>() * width;
        assert!((density - 1.0).abs() < 1e-12);
    }

    #[test]
    fn boundary_aligns_a_bin_edge() {
        let data = compute(&[0.3, 1.7, 2.2, 3.9], r#"{"binwidth": 1, "boundary": 0}"#);
        let x = values(&data, Aesthetic::X);
        for center in x {
            let edge = center - 0.5;
            assert!((edge - edge.round()).abs() < 1e-9, "{center}");
        }
    }

    #[test]
    fn breaks_bin_between_them() {
        let data = compute(&[0.0, 1.0, 1.5, 3.0, 9.0], r#"{"breaks": [3, 0, 1]}"#);
        assert_eq!(values(&data, Aesthetic::X), [0.5, 2.0]);
        // 0.0 on the first break: first bin; 1.0 on an inner break: left bin.
        assert_eq!(values(&data, Computed::Count), [2.0, 2.0]);
        assert_eq!(bracketing_index(&[0.0, 1.0, 3.0], 3.0), Some(1));
        assert_eq!(bracketing_index(&[0.0, 1.0, 3.0], 3.5), None);
        assert_eq!(bracketing_index(&[0.0], 0.0), None);
    }

    #[test]
    fn density_between_uneven_breaks_divides_by_the_width() {
        let data = compute(&[0.5, 2.0], r#"{"breaks": [0, 1, 3]}"#);
        // ggplot2: count / (n x width).
        assert_eq!(values(&data, Computed::Density), [0.5, 0.25]);
    }

    #[test]
    fn anchored_bins_over_a_single_value_stay_on_it() {
        for options in [
            r#"{"boundary": 0}"#,
            r#"{"center": 0}"#,
            r#"{"bins": 4, "center": 5}"#,
        ] {
            let data = compute(&[5.0, 5.0, 5.0], options);
            assert!(
                values(&data, Aesthetic::X).iter().all(|x| *x == 5.0),
                "{options}"
            );
            let count = values(&data, Computed::Count);
            assert_eq!(count.iter().sum::<f64>(), 3.0, "{options}");
        }
    }

    #[test]
    fn few_anchored_bins_keep_every_value() {
        let x: Vec<f64> = (0..=100).map(|index| index as f64 / 100.0).collect();
        for bins in 1..=6 {
            for anchor in ["boundary", "center"] {
                for position in -150..=300 {
                    let options = format!(
                        r#"{{"bins": {bins}, "{anchor}": {}}}"#,
                        position as f64 / 100.0
                    );
                    let count = values(&compute(&x, &options), Computed::Count);
                    assert_eq!(count.len(), bins, "{options}");
                    assert_eq!(count.iter().sum::<f64>(), 101.0, "{options}: {count:?}");
                }
            }
        }
    }

    #[test]
    fn few_anchored_bins_keep_every_value_far_from_zero() {
        for (offset, scale) in [(1.7e9, 1.0), (-1.7e12, 0.5), (1e6, 1e-6), (3.0, 1e-9)] {
            let x: Vec<f64> = (0..=100)
                .map(|index| offset + index as f64 * scale)
                .collect();
            for bins in 1..=4 {
                for step in -100..=300 {
                    let boundary = offset + step as f64 * scale / 2.0;
                    let options = format!(r#"{{"bins": {bins}, "boundary": {boundary:?}}}"#);
                    let count = values(&compute(&x, &options), Computed::Count);
                    assert_eq!(count.iter().sum::<f64>(), 101.0, "{options}: {count:?}");
                }
            }
        }
    }

    #[test]
    fn threshold_drops_empty_end_bins() {
        let data = compute(
            &[1.5, 2.5],
            r#"{"breaks": [0, 1, 2, 3, 4], "threshold": 0}"#,
        );
        let count = values(&data, Computed::Count);
        assert!(count[0].is_nan() && count[3].is_nan(), "{count:?}");
        assert_eq!(&count[1..3], [1.0, 1.0]);
        // Two centers remain, so the dropped bins lose theirs.
        let x = values(&data, Aesthetic::X);
        assert!(x[0].is_nan() && x[3].is_nan() && x[1] == 1.5, "{x:?}");
    }
}
