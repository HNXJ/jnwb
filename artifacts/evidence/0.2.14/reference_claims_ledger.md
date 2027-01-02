# Reference claim ledger

One line per claim cell of `docs/references.md`. `tests/test_reference_claims_ledger.py` recounts
the cells with the page's table reader and requires these lines.

A claim cell is the second column of each body row of each table on the page: the column headed
Result implemented, What jnwb follows from it, Result reproduced or Pitfall stated. Header and
separator rows are not cells. The Data format bullets sit outside a table, so they are not cells.
A cell's key is its section (the `##` heading) and its reference cell's text through the first
`(YYYY)`.

The page had 83 body rows at the 2026-10-20 reference check (commit 00947a48) and 92 now (Geyer 1992
row removed 2026-11-12 under the 2026-11-09 ruling); rows added since that check have no grade from it.

Verdicts: `cut` is a claim narrowed to what the title, abstract and code decide, as the commit
messages use the word. `reworded` is a claim a commit narrowed or rephrased. `confirmed` is a claim
the full text confirms. `kept` is a core text kept by ruling, with no full-text check. `unrecorded`
is a cell no record gives a verdict for. The 2026-10-23 ruling counts 7 claims confirmed and names
no cell, so those 7 are among the `unrecorded` lines unless a later record names them.

Source read names the commit whose diff of the cell was read, or the ruling, or `none`. A cell read against its text names the URL read and the quote (at most 15 words) that decides it; `none: <what was tried>` when no text was reachable or the text cannot decide the claim.

- claim cells: 195
- cut: 59
- reworded: 6
- confirmed: 18
- kept: 14
- unrecorded: 98

| Section | Reference | Column | Verdict | Source read |
|---|---|---|---|---|
| Signal processing | Welch, P. D. (1967) | claim | cut | 3ba28202 diff: claim cut to what the title, abstract and code decide |
| Signal processing | Thomson, D. J. (1982) | claim | cut | 3ba28202 diff: claim cut to what the title, abstract and code decide |
| Signal processing | Torrence, C., & Compo, G. P. (1998) | claim | cut | 84ba900b diff: claim cut to what the abstract and the code decide |
| Signal processing | Donoghue, T., et al. (2020) | claim | cut | 84ba900b diff: claim cut to what the abstract and the code decide |
| Signal processing | Virtanen, P., et al. (2020) | claim | confirmed | https://www.nature.com/articles/s41592-019-0686-2 "Functionality includes convolution and correlation, splines, filtering and filter design" |
| Signal processing | Shin, H., Law, R., Tsutsui, S., Moore, C. I., & Jones, S. R. (2017) | claim | unrecorded | none: added with oscillatory_bursts in 0.3.6 |
| Signal processing | Lundqvist, M., Rose, J., Herman, P., Brincat, S. L., Buschman, T. J., & Miller, E. K. (2016) | claim | unrecorded | none: added with oscillatory_bursts in 0.3.6 |
| Signal processing | Theiler, J., Eubank, S., Longtin, A., Galdrikian, B., & Farmer, J. D. (1992) | claim | unrecorded | none: added with oscillatory_bursts in 0.3.6 |
| Signal processing | Cole, S., & Voytek, B. (2019) | claim | unrecorded | none: added with cycle_by_cycle in 0.3.6 |
| Signal processing | Kim, Y. C., & Powers, E. J. (1979) | claim | unrecorded | none: added with bicoherence in 0.3.6 |
| Signal processing | Wen, H., & Liu, Z. (2016) | claim | unrecorded | none: added with irasa in 0.3.6 |
| Signal processing | Nikulin, V. V., Nolte, G., & Curio, G. (2011) | claim | unrecorded | none: added with ssd in 0.3.6 |
| Signal processing | Costa, M., Goldberger, A. L., & Peng, C.-K. (2002) | claim | unrecorded | none: added with multiscale_entropy in 0.3.6 |
| Signal processing | Richman, J. S., & Moorman, J. R. (2000) | claim | unrecorded | none: added with multiscale_entropy in 0.3.6 |
| Signal processing | Wu, S.-D., Wu, C.-W., Lin, S.-G., Lee, K.-Y., & Peng, C.-K. (2014) | claim | unrecorded | none: added with multiscale_entropy in 0.3.6 |
| Signal processing | Peng, C.-K., Buldyrev, S. V., Havlin, S., Simons, M., Stanley, H. E., & Goldberger, A. L. (1994) | claim | unrecorded | none: added with detrended_fluctuation_analysis in 0.3.6 |
| Signal processing | Hardstone, R., Poil, S.-S., Schiavone, G., Jansen, R., Nikulin, V. V., Mansvelder, H. D., & Linkenkaer-Hansen, K. (2012) | claim | unrecorded | none: added with detrended_fluctuation_analysis in 0.3.6 |
| Signal processing | Lempel, A., & Ziv, J. (1976) | claim | unrecorded | none: added with lempel_ziv_complexity in 0.3.6 |
| Signal processing | Kaspar, F., & Schuster, H. G. (1987) | claim | unrecorded | none: added with lempel_ziv_complexity in 0.3.6 |
| Signal processing | Schartner, M., Seth, A., Noirhomme, Q., Boly, M., Bruno, M.-A., Laureys, S., & Barrett, A. (2015) | claim | unrecorded | none: added with lempel_ziv_complexity in 0.3.6 |
| Signal processing | Eckmann, J.-P., Oliffson Kamphorst, S., & Ruelle, D. (1987) | claim | unrecorded | none: added with recurrence_quantification in 0.3.6 |
| Signal processing | Webber, C. L., Jr., & Zbilut, J. P. (1994) | claim | unrecorded | none: added with recurrence_quantification in 0.3.6 |
| Signal processing | Marwan, N., Carmen Romano, M., Thiel, M., & Kurths, J. (2007) | claim | unrecorded | none: added with recurrence_quantification in 0.3.6 |
| Signal processing | Bandt, C., & Pompe, B. (2002) | claim | unrecorded | none: added with permutation_entropy in 0.3.6 |
| Signal processing | Rosso, O. A., Larrondo, H. A., Martin, M. T., Plastino, A., & Fuentes, M. A. (2007) | claim | unrecorded | none: added with permutation_entropy in 0.3.6 |
| Signal processing | Fadlallah, B., Chen, B., Keil, A., & Príncipe, J. (2013) | claim | unrecorded | none: added with permutation_entropy in 0.3.6 |
| Laminar analysis | Mendoza-Halliday, D., et al. (2024) | claim | cut | 84ba900b diff: claim cut to what the abstract and the code decide |
| Laminar analysis | Bastos, A. M., et al. (2018) | claim | cut | 84ba900b diff: claim cut to what the abstract and the code decide |
| Laminar analysis | Bastos, A. M., et al. (2021) | claim | confirmed | https://elifesciences.org/articles/60824 "The cross-over between the relative power of the gamma and alpha-beta bands was used" |
| Laminar analysis | Mitzdorf, U. (1985) | claim | cut | 3ba28202 diff: claim cut to what the title, abstract and code decide |
| Laminar analysis | Nicholson, C., & Freeman, J. A. (1975) | claim | cut | 84ba900b diff: claim cut to what the abstract and the code decide |
| Laminar analysis | Major, A. J., et al. (2025) | claim | reworded | https://pmc.ncbi.nlm.nih.gov/articles/PMC13504716/ "The algorithm identifies low- and high-frequency ranges with maximal laminar power gradients" |
| Laminar analysis | Mendoza-Halliday, D., et al. (2023) | claim | cut | 84ba900b diff: claim cut to what the abstract and the code decide |
| Laminar analysis | Potworowski, J., Jakuczun, W., Łęski, S., & Wójcik, D. (2012) | claim | unrecorded | none: added with kernel_csd in 0.3.6 |
| Coherence and phase | Nolte, G., et al. (2004) | claim | cut | 3ba28202 diff: claim cut to what the title, abstract and code decide |
| Coherence and phase | Vinck, M., et al. (2011) | claim | cut | 84ba900b diff: claim cut to what the abstract and the code decide |
| Coherence and phase | Vinck, M., et al. (2010) | claim | cut | 84ba900b diff: claim cut to what the abstract and the code decide |
| Coherence and phase | Vinck, M., Battaglia, F. P., Womelsdorf, T., & Pennartz, C. M. A. (2012) | claim | unrecorded | none: added with spike_field_coupling in 0.3.6 |
| Coherence and phase | Dahlhaus, R. (2000) | claim | cut | 84ba900b diff: claim cut to what the abstract and the code decide |
| Coherence and phase | Maris, E., Schoffelen, J.-M., & Fries, P. (2007) | claim | cut | 3ba28202 diff: claim cut to what the title, abstract and code decide |
| Coherence and phase | Bastos, A. M., et al. (2020) | claim | reworded | 84ba900b diff: claim narrowed (commit: Bastos 2020 narrowed) |
| Coherence and phase | Ludwig, K. A., et al. (2009) | claim | unrecorded | none |
| Coherence and phase | Berens, P. (2009) | claim | cut | 84ba900b diff: claim cut to what the abstract and the code decide |
| Coherence and phase | Tort, A. B. L., Komorowski, R., Eichenbaum, H., & Kopell, N. (2010) | claim | confirmed | PDF (J. Neurophysiol. 104: 1195-1210, read 2026-12-17): "dividing the KL distance of the observed amplitude distribution (P) from the uniform distribution" |
| Coherence and phase | Canolty, R. T., Edwards, E., Dalal, S. S., Soltani, M., Nagarajan, S. S., Kirsch, H. E., Berger, M. S., Barbaro, N. M., & Knight, R. T. (2006) | claim | confirmed | PDF (Science 313: 1626-1628, read 2026-12-17): "The (normalized) temporal mean of this composite signal provides a sensitive measure" |
| Coherence and phase | Davis, Z. W., Muller, L., Martinez-Trujillo, J., Sejnowski, T., & Reynolds, J. H. (2020) | claim | unrecorded | none: added with generalized_phase in 0.3.6 |
| Coherence and phase | Rubino, D., Robbins, K. A., & Hatsopoulos, N. G. (2006) | claim | unrecorded | none: added with generalized_phase in 0.3.6 |
| Coherence and phase | Lachaux, J.-P., Lutz, A., Rudrauf, D., Cosmelli, D., Le Van Quyen, M., Martinerie, J., & Varela, F. (2002) | claim | unrecorded | none: added with wavelet_coherence in 0.3.6 |
| Coherence and phase | Tallon-Baudry, C., Bertrand, O., Delpuech, C., & Pernier, J. (1996) | claim | unrecorded | none: added with inter_trial_phase_coherence in 0.3.6 |
| Directed connectivity | Granger, C. W. J. (1969) | claim | cut | 3ba28202 diff: claim cut to what the title, abstract and code decide |
| Directed connectivity | Geweke, J. (1982) | claim | cut | 3ba28202 diff: claim cut to what the title, abstract and code decide |
| Directed connectivity | Geweke, J. F. (1984) | claim | cut | 3ba28202 diff: claim cut to what the title, abstract and code decide |
| Directed connectivity | Lütkepohl, H. (2005) | claim | cut | 3ba28202 diff: claim cut to what the title, abstract and code decide |
| Directed connectivity | Nolte, G., et al. (2008) | claim | cut | 84ba900b diff: claim cut to what the abstract and the code decide |
| Directed connectivity | Schreiber, T. (2000) | claim | confirmed | https://arxiv.org/pdf/nlin/0001042 (preprint; PRL text not reachable) "by which we deﬁne the transfer entropy" |
| Directed connectivity | Marschinski, R., & Kantz, H. (2002) | claim | cut | 84ba900b diff: claim cut to what the abstract and the code decide |
| Directed connectivity | Wilson, G. T. (1972) | claim | cut | 3ba28202 diff: claim cut to what the title, abstract and code decide |
| Directed connectivity | Dhamala, M., Rangarajan, G., & Ding, M. (2008) | claim | cut | 84ba900b diff: claim cut to what the abstract and the code decide |
| Coherence and phase | Hipp, J. F., Hawellek, D. J., Corbetta, M., Siegel, M., & Engel, A. K. (2012) | claim | unrecorded | none: added with amplitude_envelope_correlation in 0.3.6 |
| Coherence and phase | Kuramoto, Y. (1984) | claim | unrecorded | none: added with kuramoto_metastability in 0.3.6 |
| Coherence and phase | Shanahan, M. (2010) | claim | unrecorded | none: added with kuramoto_metastability in 0.3.6 |
| Coherence and phase | Cabral, J., Hugues, E., Sporns, O., & Deco, G. (2011) | claim | unrecorded | none: added with kuramoto_metastability in 0.3.6 |
| Directed connectivity | Haufe, S., Nikulin, V. V., Müller, K.-R., & Nolte, G. (2013) | claim | cut | 3ba28202 diff: claim cut to what the title, abstract and code decide |
| Directed connectivity | Winkler, I., Panknin, D., Bartz, D., Müller, K.-R., & Haufe, S. (2016) | claim | cut | 3ba28202 diff: claim cut to what the title, abstract and code decide |
| Information measures | Shannon, C. E. (1948) | claim | cut | 3ba28202 diff: claim cut to what the title, abstract and code decide |
| Information measures | Ince, R. A. A., Giordano, B. L., Kayser, C., Rousselet, G. A., Gross, J., & Schyns, P. G. (2017) | claim | unrecorded | none: added with gaussian_copula_mi in 0.3.6 |
| Information measures | Barrett, A. B. (2015) | claim | unrecorded | none: added with partial_information_decomposition in 0.3.6 |
| Statistics | Maris, E., & Oostenveld, R. (2007) | claim | cut | 3ba28202 diff: claim cut to what the title, abstract and code decide |
| Statistics | Phipson, B., & Smyth, G. K. (2010) | claim | cut | 84ba900b diff: claim cut to what the abstract and the code decide |
| Statistics | Benjamini, Y., & Hochberg, Y. (1995) | claim | cut | 3ba28202 diff: claim cut to what the title, abstract and code decide |
| Statistics | Benjamini, Y., & Yekutieli, D. (2001) | claim | cut | 3ba28202 diff: claim cut to what the title, abstract and code decide |
| Statistics | Przyborowski, J., & Wilenski, H. (1940) | claim | cut | 84ba900b diff: claim cut to what the abstract and the code decide |
| Statistics | Clopper, C. J., & Pearson, E. S. (1934) | claim | cut | 3ba28202 diff: claim cut to what the title, abstract and code decide |
| Statistics | Pitman, E. J. G. (1937) | claim | cut | 84ba900b diff: claim cut to what the abstract and the code decide |
| Statistics | Mann, H. B., & Whitney, D. R. (1947) | claim | cut | 84ba900b diff: claim cut to what the abstract and the code decide |
| Statistics | Efron, B. (1979) | claim | cut | 3ba28202 diff: claim cut to what the title, abstract and code decide |
| Spiking population measures | Fleiss, J. L. (1971) | claim | cut | 84ba900b diff: claim cut to what the abstract and the code decide |
| Spiking population measures | Cohen, M. R., & Kohn, A. (2011) | claim | cut | 3ba28202 diff: claim cut to what the title, abstract and code decide |
| Spiking population measures | de la Rocha, J., Doiron, B., Shea-Brown, E., Josić, K., & Reyes, A. (2007) | claim | cut | 3ba28202 diff: claim cut to what the title, abstract and code decide |
| Spiking population measures | Churchland, M. M., et al. (2010) | claim | cut | 3ba28202 diff: claim cut to what the title, abstract and code decide |
| Spiking population measures | Wagenaar, D. A., Pine, J., & Potter, S. M. (2006) | claim | cut | 3ba28202 diff: claim cut to what the title, abstract and code decide |
| Spiking population measures | Gerstein, G. L., & Kiang, N. Y.-S. (1960) | claim | cut | 3ba28202 diff: claim cut to what the title, abstract and code decide |
| Spiking population measures | Nawrot, M. P., Aertsen, A., & Rotter, S. (1999) | claim | cut | 84ba900b diff: claim cut to what the abstract and the code decide |
| Unit quality | Siegle, J. H., et al. (2021) | claim | cut | 84ba900b diff: claim cut to what the abstract and the code decide |
| Unit quality | Jia, X., et al. (2019) | claim | cut | 84ba900b diff: claim cut to what the abstract and the code decide |
| Unit quality | Shinomoto, S., et al. (2009) | claim | cut | 3ba28202 diff: claim cut to what the title, abstract and code decide; lvr (eq. 4) note appended for spike_regularity_and_bursts in 0.3.6 |
| Unit quality | Hill, D. N., Mehta, S. B., & Kleinfeld, D. (2011) | claim | cut | 3ba28202 diff: claim cut to what the title, abstract and code decide |
| Unit quality | Llobet, V., Wyngaard, A., & Barbour, B. (2022) | claim | reworded | https://www.biorxiv.org/content/10.1101/2022.02.08.479192v1.full "We shall use the estimate for random contamination of Eq. (3)" |
| Unit quality | Cohen, J. (1960) | claim | cut | 3ba28202 diff: claim cut to what the title, abstract and code decide |
| Waveform clustering | Lee, E. K., et al. (2021) | claim | confirmed | https://elifesciences.org/articles/67490 "extracted for a duration of 1.6 ms with a pre-trough period of 0.4 ms" |
| Waveform clustering | Lee, K., Carr, N., Perliss, A., & Chandrasekaran, C. (2023) | claim | reworded | https://pmc.ncbi.nlm.nih.gov/articles/PMC10220268/ "Normalize the array by dividing each value by the maximum value in each row" |
| Waveform clustering | McInnes, L., Healy, J., & Melville, J. (2018) | claim | cut | 3ba28202 diff: claim cut to what the title, abstract and code decide |
| Waveform clustering | Blondel, V. D., Guillaume, J.-L., Lambiotte, R., & Lefebvre, E. (2008) | claim | cut | 3ba28202 diff: claim cut to what the title, abstract and code decide |
| Waveform clustering | Lambiotte, R., Delvenne, J.-C., & Barahona, M. (2008) | claim | reworded | https://arxiv.org/pdf/0812.1770 "is equivalent up to a linear transformation to the tuneable Hamiltonian" |
| Multimodal unit graphs | Hao, Y., et al. (2021) | claim | confirmed | https://doi.org/10.1016/j.cell.2021.04.048 "identify the 20 cells in the dataset with the lowest non-zero Jaccard similarity" |
| Multimodal unit graphs | Lee, E. K., et al. (2026) | claim | confirmed | https://doi.org/10.1038/s41467-026-71331-0 "the pair-wise affinities are symmetrized by calculating the fuzzy union" |
| Representational analysis | Kriegeskorte, N., et al. (2008) | claim | cut | 3ba28202 diff: claim cut to what the title, abstract and code decide |
| Representational analysis | Gretton, A., et al. (2005) | claim | cut | 3ba28202 diff: claim cut to what the title, abstract and code decide |
| Representational analysis | Kornblith, S., et al. (2019) | claim | cut | 3ba28202 diff: claim cut to what the title, abstract and code decide |
| Representational analysis | Robert, P., & Escoufier, Y. (1976) | claim | cut | 3ba28202 diff: claim cut to what the title, abstract and code decide |
| Representational analysis | Székely, G. J., Rizzo, M. L., & Bakirov, N. K. (2007) | claim | cut | 3ba28202 diff: claim cut to what the title, abstract and code decide |
| Representational analysis | Cunningham, J. P., & Yu, B. M. (2014) | claim | cut | 3ba28202 diff: claim cut to what the title, abstract and code decide |
| Representational analysis | Varma, S., & Simon, R. (2006) | claim | cut | 3ba28202 diff: claim cut to what the title, abstract and code decide |
| Representational analysis | Cortes, C., & Vapnik, V. (1995) | claim | cut | 3ba28202 diff: claim cut to what the title, abstract and code decide |
| Representational analysis | King, J.-R., & Dehaene, S. (2014) | claim | unrecorded | none: added with temporal_generalization in 0.3.6 |
| Representational analysis | Haufe, S., Meinecke, F., Görgen, K., Dähne, S., Haynes, J.-D., Blankertz, B., & Bießmann, F. (2014) | claim | unrecorded | none: added with decoder_activation_patterns in 0.3.6 |
| Representational analysis | Nili, H., Wingfield, C., Walther, A., Su, L., Marslen-Wilson, W., & Kriegeskorte, N. (2014) | claim | unrecorded | none: added with rsa_noise_ceiling in 0.3.6 |
| Representational analysis | Walther, A., Nili, H., Ejaz, N., Alink, A., Kriegeskorte, N., & Diedrichsen, J. (2016) | claim | unrecorded | none: added with crossnobis_rdm in 0.3.6 |
| Representational analysis | Ledoit, O., & Wolf, M. (2004) | claim | unrecorded | none: added with crossnobis_rdm in 0.3.6 |
| Directed connectivity | Semedo, J. D., Zandvakili, A., Machens, C. K., Yu, B. M., & Kohn, A. (2019) | claim | unrecorded | none: added with communication_subspace in 0.3.6 |
| Directed connectivity | Hotelling, H. (1936) | claim | unrecorded | none: added with canonical_correlation in 0.3.6 |
| Directed connectivity | Vinod, H. D. (1976) | claim | unrecorded | none: added with canonical_correlation in 0.3.6 |
| Directed connectivity | Hardoon, D. R., Szedmák, S., & Shawe-Taylor, J. (2004) | claim | unrecorded | none: added with canonical_correlation in 0.3.6 |
| Directed connectivity | Semedo, J. D., Gokcen, E., Machens, C. K., Kohn, A., & Yu, B. M. (2020) | claim | unrecorded | none: added with canonical_correlation in 0.3.6 |
| Directed connectivity | Kettenring, J. R. (1971) | claim | unrecorded | none: added with multiset_cca in 0.3.6 |
| Directed connectivity | Baccalá, L. A., & Sameshima, K. (2001) | claim | unrecorded | none: added with partial_directed_coherence in 0.3.6 |
| Directed connectivity | Baccalá, L. A., Takahashi, D. Y., & Sameshima, K. (2007) | claim | unrecorded | none: added with partial_directed_coherence in 0.3.6 |
| Directed connectivity | Kamiński, M. J., & Blinowska, K. J. (1991) | claim | unrecorded | none: added with partial_directed_coherence in 0.3.6 |
| Directed connectivity | Jiang, H., Bahramisharif, A., van Gerven, M. A. J., & Jensen, O. (2015) | claim | unrecorded | none: added with cross_frequency_directionality in 0.3.6 |
| Directed connectivity | Sugihara, G., May, R., Ye, H., Hsieh, C.-h., Deyle, E., Fogarty, M., & Munch, S. (2012) | claim | unrecorded | none: added with `convergent_cross_mapping` in 0.3.6 |
| Directed connectivity | Takens, F. (1981) | claim | unrecorded | none: added with `convergent_cross_mapping` in 0.3.6 |
| Representational analysis | Churchland, M. M., Cunningham, J. P., Kaufman, M. T., Foster, J. D., Nuyujukian, P., Ryu, S. I., & Shenoy, K. V. (2012) | claim | unrecorded | none: added with jpca in 0.3.6 |
| Representational analysis | Elsayed, G. F., & Cunningham, J. P. (2017) | claim | unrecorded | none: added with jpca in 0.3.6 |
| Representational analysis | Kobak, D., Brendel, W., Constantinidis, C., Feierstein, C. E., Kepecs, A., Mainen, Z. F., Qi, X.-L., Romo, R., Uchida, N., & Machens, C. K. (2016) | claim | unrecorded | none: added with dpca in 0.3.6 |
| Representational analysis | Rubin, D. B., & Thayer, D. T. (1982) | claim | unrecorded | none: added with factor_analysis in 0.3.6 |
| Representational analysis | Yu, B. M., Cunningham, J. P., Santhanam, G., Ryu, S. I., Shenoy, K. V., & Sahani, M. (2009) | claim | unrecorded | none: added with factor_analysis and extended with gpfa in 0.3.6 |
| Representational analysis | Stringer, C., Pachitariu, M., Steinmetz, N., Carandini, M., & Harris, K. D. (2019) | claim | unrecorded | none: added with cross_validated_pca in 0.3.6 |
| Representational analysis | Russo, A. A., Bittner, S. R., Perkins, S. M., Seely, J. S., London, B. M., Lara, A. H., Miri, A., Marshall, N. J., Kohn, A., Jessell, T. M., Abbott, L. F., Cunningham, J. P., & Churchland, M. M. (2018) | claim | unrecorded | none: added with trajectory_tangling in 0.3.6 |
| Representational analysis | Björck, Å., & Golub, G. H. (1973) | claim | unrecorded | none: added with subspace_alignment in 0.3.6 |
| Representational analysis | Elsayed, G. F., Lara, A. H., Kaufman, M. T., Churchland, M. M., & Cunningham, J. P. (2016) | claim | unrecorded | none: added with subspace_alignment in 0.3.6 |
| Representational analysis | Facco, E., d'Errico, M., Rodriguez, A., & Laio, A. (2017) | claim | unrecorded | none: added with intrinsic_dimensionality in 0.3.6 |
| Representational analysis | Schmid, P. J. (2010) | claim | unrecorded | none: added with dynamic_mode_decomposition in 0.3.6 |
| Representational analysis | Brunton, B. W., Johnson, L. A., Ojemann, J. G., & Kutz, J. N. (2016) | claim | unrecorded | none: added with dynamic_mode_decomposition in 0.3.6 |
| Representational analysis | Williams, A. H., Kim, T. H., Wang, F., Vyas, S., Ryu, S. I., Shenoy, K. V., Schnitzer, M., Kolda, T. G., & Ganguli, S. (2018) | claim | unrecorded | none: added with tensor_component_analysis in 0.3.6 |
| Representational analysis | Kolda, T. G., & Bader, B. W. (2009) | claim | unrecorded | none: added with tensor_component_analysis in 0.3.6 |
| Representational analysis | Kanitscheider, I., Coen-Cagli, R., Kohn, A., & Pouget, A. (2015) | claim | unrecorded | none: added with fisher_information in 0.3.6 |
| Representational analysis | Moreno-Bote, R., Beck, J., Kanitscheider, I., Pitkow, X., Latham, P., & Pouget, A. (2014) | claim | unrecorded | none: added with fisher_information in 0.3.6 |
| Spiking population measures | Rabiner, L. R. (1989) | claim | unrecorded | none: added with poisson_hmm in 0.3.6 |
| Spiking population measures | Escola, S., Fontanini, A., Katz, D., & Paninski, L. (2011) | claim | unrecorded | none: added with poisson_hmm in 0.3.6 |
| Spiking population measures | Truccolo, W., Eden, U. T., Fellows, M. R., Donoghue, J. P., & Brown, E. N. (2005) | claim | unrecorded | none: added with point_process_glm in 0.3.6 |
| Spiking population measures | Pillow, J. W., Shlens, J., Paninski, L., Sher, A., Litke, A. M., Chichilnisky, E. J., & Simoncelli, E. P. (2008) | claim | unrecorded | none: added with point_process_glm in 0.3.6 |
| Spiking population measures | Amarasingham, A., Harrison, M. T., Hatsopoulos, N. G., & Geman, S. (2012) | claim | unrecorded | none: added with cross_correlogram in 0.3.6 |
| Spiking population measures | Fujisawa, S., Amarasingham, A., Harrison, M. T., & Buzsáki, G. (2008) | claim | unrecorded | none: added with cross_correlogram in 0.3.6 |
| Spiking population measures | Smith, M. A., & Kohn, A. (2008) | claim | unrecorded | none: added with cross_correlogram in 0.3.6 |
| Spiking population measures | Fries, P., Reynolds, J. H., Rorie, A. E., & Desimone, R. (2001) | claim | unrecorded | none: added with spike_triggered_average in 0.3.6 |
| Spiking population measures | Schwartz, O., Pillow, J. W., Rust, N. C., & Simoncelli, E. P. (2006) | claim | unrecorded | none: added with spike_triggered_average in 0.3.6 |
| Spiking population measures | Victor, J. D., & Purpura, K. P. (1997) | claim | unrecorded | none: added with spike_train_distance in 0.3.6 |
| Spiking population measures | van Rossum, M. C. W. (2001) | claim | unrecorded | none: added with spike_train_distance in 0.3.6 |
| Spiking population measures | Okun, M., Steinmetz, N. A., Cossell, L., Iacaruso, M. F., Ko, H., Barthó, P., Moore, T., Hofer, S. B., Mrsic-Flogel, T. D., Carandini, M., & Harris, K. D. (2015) | claim | unrecorded | none: added with population_coupling in 0.3.6 |
| Spiking population measures | Murray, J. D., Bernacchia, A., Freedman, D. J., Romo, R., Wallis, J. D., Cai, X., Padoa-Schioppa, C., Pasternak, T., Seo, H., Lee, D., & Wang, X.-J. (2014) | claim | unrecorded | none: added with intrinsic_timescale in 0.3.6 |
| Spiking population measures | Lopes-dos-Santos, V., Ribeiro, S., & Tort, A. B. L. (2013) | claim | unrecorded | none: added with detect_cell_assemblies in 0.3.6 |
| Spiking population measures | Marchenko, V. A., & Pastur, L. A. (1967) | claim | unrecorded | none: added with detect_cell_assemblies in 0.3.6 |
| Spiking population measures | Hyvärinen, A. (1999) | claim | unrecorded | none: added with detect_cell_assemblies in 0.3.6 |
| Spiking population measures | Shinomoto, S., Shima, K., & Tanji, J. (2003) | claim | unrecorded | none: added with spike_regularity_and_bursts in 0.3.6 |
| Spiking population measures | Holt, G. R., Softky, W. R., Koch, C., & Douglas, R. J. (1996) | claim | unrecorded | none: added with spike_regularity_and_bursts in 0.3.6 |
| Spiking population measures | Legendy, C. R., & Salcman, M. (1985) | claim | unrecorded | none: added with spike_regularity_and_bursts in 0.3.6 |
| Artifact detection and repair | Bigdely-Shamlo, N., et al. (2015) | claim | cut | 3ba28202 diff: claim cut to what the title, abstract and code decide |
| Artifact detection and repair | Leys, C., et al. (2013) | claim | cut | 3ba28202 diff: claim cut to what the title, abstract and code decide |
| Core texts | Oppenheim, A. V., & Willsky, A. S. (1997) | claim | kept | ruling 2026-10-23 (keep the 14 core texts); todo row 11 |
| Core texts | Oppenheim, A. V., & Schafer, R. W. (2010) | claim | kept | ruling 2026-10-23 (keep the 14 core texts); todo row 11 |
| Core texts | Percival, D. B., & Walden, A. T. (1993) | claim | kept | ruling 2026-10-23 (keep the 14 core texts); todo row 11 |
| Core texts | Bendat, J. S., & Piersol, A. G. (2010) | claim | kept | ruling 2026-10-23 (keep the 14 core texts); todo row 11 |
| Core texts | Mitra, P., & Bokil, H. (2007) | claim | kept | ruling 2026-10-23 (keep the 14 core texts); todo row 11 |
| Core texts | Cohen, M. X. (2014) | claim | kept | ruling 2026-10-23 (keep the 14 core texts); todo row 11 |
| Core texts | Nunez, P. L., & Srinivasan, R. (2005) | claim | kept | ruling 2026-10-23 (keep the 14 core texts); todo row 11 |
| Core texts | Grün, S., & Rotter, S. (2010) | claim | kept | ruling 2026-10-23 (keep the 14 core texts); todo row 11 |
| Core texts | Efron, B., & Tibshirani, R. J. (1993) | claim | kept | ruling 2026-10-23 (keep the 14 core texts); todo row 11 |
| Core texts | Good, P. I. (2004) | claim | kept | ruling 2026-10-23 (keep the 14 core texts); todo row 11 |
| Core texts | Cover, T. M., & Thomas, J. A. (2005) | claim | kept | ruling 2026-10-23 (keep the 14 core texts); todo row 11 |
| Core texts | Hastie, T., Tibshirani, R., & Friedman, J. (2009) | claim | kept | ruling 2026-10-23 (keep the 14 core texts); todo row 11 |
| Core texts | Fisher, N. I. (1993) | claim | kept | ruling 2026-10-23 (keep the 14 core texts); todo row 11 |
| Core texts | Mardia, K. V., & Jupp, P. E. (2000) | claim | kept | ruling 2026-10-23 (keep the 14 core texts); todo row 11 |
| Studies jnwb reproduces | Fleiss, J. L. (1971) | claim | confirmed | Hamm's confirmation of the cell as written (rulings of 2026-10-26); no open text was reachable (doi.apa.org 403) |
| Studies jnwb reproduces | Hill, D. N., Mehta, S. B., & Kleinfeld, D. (2011) | claim | confirmed | https://pmc.ncbi.nlm.nih.gov/articles/PMC3123734/ "an observation of r = 20 refractory period violations yields an estimate of" |
| Studies jnwb reproduces | Major, A. J., et al. (2025) | claim | confirmed | receipts tests/fixtures/vflip2_matlab_reference.json (e5c56bcf; source vFLIP2.m, dryad_version 8, 2025-11-04) and tests/fixtures/vflip2_from_lfp_matlab_reference.json (fc942bd5): "run in MATLAB R2024a on seeded synthetic laminar LFP"; the cited tests pass at 4c192be9 |
| Studies jnwb reproduces | Siegle, J. H., et al. (2021) | claim | confirmed | receipt artifacts/evidence/0.2.9/unit_qc_inventory.md (b48bd9a7; section D, read at 919992748a53): "Agreement with the source functions, run on the same inputs with no correction factor"; tests/test_unit_quality.py (6893ef47) pins the values; the "(Jia et al.)" attribution is unchecked, since neither paper was read |
| Studies jnwb reproduces | Tort, A. B. L., Komorowski, R., Eichenbaum, H., & Kopell, N. (2010) | claim | confirmed | PDF (J. Neurophysiol. 104: 1195-1210, read 2026-12-17) and receipt artifacts/benchmarks/calibration/tort2010_replication_and_critique.md: "dividing the KL distance of the observed amplitude distribution (P) from the uniform distribution" |
| Pitfalls | Bastos, A. M., & Schoffelen, J.-M. (2016) | claim | confirmed | https://www.frontiersin.org/journals/systems-neuroscience/articles/10.3389/fnsys.2015.00175/full "which is inherently unbiased, such as PPC" |
| Pitfalls | Vezoli, J., et al. (2021) | claim | confirmed | https://pmc.ncbi.nlm.nih.gov/articles/PMC8639786/ "excluding sites within a 2-mm radius to avoid residual volume conduction effects" |
| Pitfalls | Friston, K. J., et al. (2014) | claim | reworded | 00947a48 diff: claim reworded to what the abstract says (Friston 2014 row) |
| Pitfalls | Barnett, L., & Seth, A. K. (2011) | claim | confirmed | Europe PMC abstract (PMID 21864571; ScienceDirect 403) https://www.ebi.ac.uk/europepmc/webservices/rest/search?query=DOI:%2210.1016/j.jneumeth.2011.08.010%22&format=json&resultType=core "as a consequence of large increases in empirical model order induced by filtering" |
| Pitfalls | Nejat, H., & Hajipour Sardouie, S. (2021) | claim | confirmed | the first author's confirmation of the cell as written (rulings of 2026-10-26) |
| Receptive field mapping | Jones, J. P., & Palmer, L. A. (1987) | claim | unrecorded | none: added with jnwb.rf in 0.3.0 |
| Receptive field mapping | DeAngelis, G. C., Ohzawa, I., & Freeman, R. D. (1995) | claim | unrecorded | none: added with jnwb.rf in 0.3.0 |
| Data format | Rübel, O., Tritt, A., Ly, R., Dichter, B. K., Ghosh, S., Niu, L., Baker, P., Soltesz, I., Ng, L., Svoboda, K., Frank, L., & Bouchard, K. E. (2022) | claim | confirmed | https://elifesciences.org/articles/78362 "allow convenient interfaces for writing and reading data according to the NWB schema" |
| Representational analysis | Cohen, M. X. (2022) | claim | unrecorded | none: added with `ged` |
| Representational analysis | Bernardi, S., Benna, M. K., Rigotti, M., Munuera, J., Fusi, S., & Salzman, C. D. (2020) | claim | unrecorded | none: added with `ccgp` |
| Representational analysis | Crosse, M. J., Di Liberto, G. M., Bednar, A., & Lalor, E. C. (2016) | claim | unrecorded | none: added with `temporal_response_function` in 0.3.6 |
| Representational analysis | Theunissen, F. E., David, S. V., Singh, N. C., Hsu, A., Vinje, W. E., & Gallant, J. L. (2001) | claim | unrecorded | none: added with `temporal_response_function` in 0.3.6 |
| Representational analysis | Holdgraf, C. R., Rieger, J. W., Micheli, C., Martin, S., Knight, R. T., & Theunissen, F. E. (2017) | claim | unrecorded | none: added with `temporal_response_function` in 0.3.6 |
| Spiking population measures | Wilting, J., & Priesemann, V. (2018) | claim | unrecorded | none: added with `branching_ratio` in 0.3.6 |
| Spiking population measures | Beggs, J. M., & Plenz, D. (2003) | claim | unrecorded | none: added with `neuronal_avalanches` in 0.3.6 |
| Spiking population measures | Clauset, A., Shalizi, C. R., & Newman, M. E. J. (2009) | claim | unrecorded | none: added with `neuronal_avalanches` in 0.3.6 |
| Spiking population measures | Friedman, N., Ito, S., Brinkman, B. A. W., Shimono, M., DeVille, R. E. L., Dahmen, K. A., Beggs, J. M., & Butler, T. C. (2012) | claim | unrecorded | none: added with `neuronal_avalanches` in 0.3.6 |
| Spiking population measures | Vuong, Q. H. (1989) | claim | unrecorded | none: added with `neuronal_avalanches` in 0.3.6 |
