# Test catalogue

168 tests, all offline (OSRM and Nominatim are replaced by recorded or mocked responses). Run: `uv run pytest`.

The property and random-input tests run hundreds of generated cases each; the counts below count each test once per parameter set.

## 1. Behaviour: what the brief asks for

**Optimizer** (`routing/tests/test_fuel_optimizer.py`)

| Test | Proves |
|---|---|
| `test_shortcut_trap_costs_130_not_170` | "Fill up at the cheapest station in reach" overpays; we buy 10 gal at A, then 40 at C |
| `test_per_leg_dp_trap_costs_130_not_160` | Fuel still in the tank at a stop is used, not wasted |
| `test_carry_over_trap_costs_280_not_300` | Cheap fuel is carried past a pricey station |
| `test_detour_trap_prefers_on_route_station` | A slightly cheaper station far off the road is not worth the detour |
| `test_short_trip_needs_no_stops` | Trips within the starting tank need no stops |
| `test_station_exactly_500_miles_ahead_is_reachable` | The 500-mile limit is inclusive |
| `test_gap_longer_than_range_raises_infeasible_route_error` | A gap > 500 mi is reported with its start and end miles |
| `test_equal_cost_plans_prefer_fewer_stops` | Ties go to fewer stops |
| `test_stop_costs_sum_to_total_cost` | Total = sum of stops; each stop = gallons × price |
| `test_gallon_ledger_balances` | start + bought − burned = end |
| `test_no_leg_exceeds_max_range` | No leg > 500 mi; tank never below 0 or above 50 gal |
| `test_a_near_station_with_a_long_detour_does_not_hide_an_easy_one` | Regression found by the property test |
| `test_greedy_reference_agrees_on_the_brief_example` | The test-only greedy reference is itself correct |

**Places** (`routing/tests/test_geocoding.py`)

| Test | Proves |
|---|---|
| `test_normalize_place_name` (6) | "St. Louis" = "saint louis", accents and punctuation removed |
| `test_city_and_state_resolve_offline_in_any_spelling` (3) | "Chicago, IL" = "chicago,il" = "Chicago, Illinois", with no network call |
| `test_bare_city_name_resolves_when_one_place_clearly_dominates` | "Chicago" alone means Chicago, IL |
| `test_bare_ambiguous_city_name_lists_candidates` | "Springfield" alone asks for a state and lists options |
| `test_coordinates_resolve_offline_to_their_state` | "lat,lon" works offline |
| `test_places_outside_the_usa_are_rejected` (3) | Toronto, and points in Canada and Mexico |
| `test_alaska_and_hawaii_are_outside_station_coverage` (3) | No prices outside the 48 contiguous states |
| `test_invalid_input_is_rejected` (4) | Empty, blank, too long, impossible coordinates |
| `test_unknown_place_explains_the_accepted_formats` | Unknown places get a clear 422 |
| `test_street_address_falls_back_to_nominatim_once_then_uses_the_cache` | Addresses work; the geocoder is called once |
| `test_state_at_returns_none_in_the_ocean` | Points outside every state are not in the USA |

**Geometry and corridor** (`test_geo.py`, `test_corridor.py`)

| Test | Proves |
|---|---|
| `test_haversine_matches_known_great_circle_distances` (3) | NYC–LA 2,446 mi, Chicago–Indianapolis 165 mi |
| `test_resampling_is_even_and_matches_the_road_distance` | Samples are evenly spaced; total length matches OSRM |
| `test_chord_and_miles_convert_both_ways`, `test_unit_vectors_have_length_one` | KD-tree distance helpers |
| `test_station_on_the_route_gets_its_route_mile_and_no_detour` | Route mile within 0.25 mi |
| `test_detour_is_twice_the_offset_times_the_road_factor` | Detour = 2 × offset × 1.3 |
| `test_stations_outside_the_corridor_are_left_out` | More than 10 mi off route, or past the ends |
| `test_stations_come_back_in_route_order`, `test_a_station_just_before_the_start_maps_to_mile_zero`, `test_empty_station_table_gives_no_candidates` | Ordering and edges |
| `test_polyline_decoder_matches_the_reference_library_on_a_real_route`, `..._round_trips_random_points`, `..._handles_an_empty_string` | The fast NumPy decoder gives the same points as the `polyline` package |

**Speed plumbing** (`test_warmup.py`, `test_renderers.py`)

| Test | Proves |
|---|---|
| `test_warm_up_loads_stations_so_the_first_request_does_not` | Startup does the slow loading, not the first request |
| `test_warm_up_opens_the_osrm_connection_without_a_routing_call` | The OSRM connection is opened with a HEAD request, not a route |
| `test_warm_up_does_not_fail_when_stations_are_not_loaded_yet`, `test_warm_up_ignores_an_unreachable_osrm` | Startup never fails because of data or OSRM |
| `test_orjson_renderer_gives_the_same_json_as_the_standard_renderer`, `..._returns_an_empty_body_for_no_data` | The faster JSON encoder changes nothing in the output |

**OSRM client** (`test_osrm_client.py`)

| Test | Proves |
|---|---|
| `test_requests_the_full_route_as_lon_lat_pairs` | URL, parameters and User-Agent |
| `test_converts_meters_to_miles_and_decodes_the_geometry` | Units and geometry |
| `test_no_road_route_raises_no_route_error` (2) | NoRoute / NoSegment → 422 |
| `test_http_429_raises_rate_limited_error` | → 503 |
| `test_timeout_raises_timeout_error` | → 504 |
| `test_broken_upstream_responses_raise_upstream_error` (7), `test_connection_failure_raises_upstream_error` | → 502 |

**Station data** (`stations/tests/test_load_stations.py`)

| Test | Proves |
|---|---|
| `test_loads_every_station_from_the_committed_file` | All 6,626 US stations load |
| `test_running_twice_gives_the_same_result` | The load is idempotent |
| `test_updates_changed_prices_and_removes_stations_no_longer_listed` | Reloads stay in sync |
| `test_a_bad_row_leaves_the_database_unchanged` | One transaction: all or nothing |
| `test_committed_data_follows_the_cleaning_rules` | Canada dropped, whitespace trimmed, mean price per station |

## 2. Integration: the full API (`routing/tests/test_route_api.py`)

| Test | Proves |
|---|---|
| `test_new_york_to_los_angeles_returns_a_complete_plan` | Response shape, geometry, `map_url`, several stops |
| `test_totals_add_up_and_the_gallon_ledger_balances` | Numbers reconcile in the JSON itself |
| `test_no_leg_is_longer_than_500_miles` | Rebuilt from the response alone |
| `test_exactly_one_routing_call_and_no_geocoding_calls` | **One** OSRM call, counted by the mock |
| `test_repeat_request_is_served_from_the_cache_with_no_outside_calls` | Different spelling, same cache entry, 0 calls |
| `test_response_reports_timings_for_every_stage` | `meta.timings_ms` |
| `test_short_trip_has_no_stops_and_explains_why` | Chicago → Indianapolis |
| `test_a_stretch_with_no_stations_returns_422_naming_the_gap` | Gap error end to end |
| `test_bad_requests_return_problem_json` (7) | 400 / 422 with RFC 9457 bodies |
| `test_routing_failures_map_to_clear_statuses` (4) | 503 / 504 (with `Retry-After`) / 502 / 422 |
| `test_missing_station_data_returns_503_with_the_fix` | Tells you to run `load_stations` |
| `test_map_page_draws_the_route`, `test_map_page_shows_errors_in_plain_words` | `/map` page |
| `test_openapi_schema_and_swagger_docs_load` | `/api/schema/`, `/api/docs/` |

## 3. Property: the optimizer equals brute force (`test_fuel_optimizer_properties.py`)

| Test | Proves |
|---|---|
| `test_optimizer_matches_brute_force` | 400 random routes per run (6,000 checked once locally) with detours and ties: same cost as trying every set of stops |
| `test_optimizer_matches_greedy_when_there_are_no_detours` | Same cost as the classic greedy, which is exact without detours |
| `test_brute_force_oracle_finds_130_on_the_brief_example` | The oracle itself is right |

## 4. Extreme: boundaries and limits (`test_fuel_optimizer_extremes.py`)

| Test | Proves |
|---|---|
| `test_no_stations_and_a_route_within_range_needs_no_stops` / `..._beyond_range_is_infeasible` | Empty station list |
| `test_a_tiny_route_needs_no_stops` | 0.1-mile route |
| `test_a_leg_of_exactly_500_miles_is_feasible` / `test_a_leg_one_hundredth_of_a_mile_too_long_is_infeasible` | The limit, to 0.01 mi |
| `test_a_detour_that_pushes_a_leg_past_500_miles_makes_the_station_unusable` | Detours count against range |
| `test_start_fuel_above_tank_size_is_capped_at_a_full_tank`, `test_starting_empty_needs_a_station_at_the_start` | Odd tank inputs |
| `test_stations_before_the_start_or_after_the_finish_are_ignored` | Out-of-route stations |
| `test_extreme_prices_still_give_a_consistent_plan` | $0.001 and $999 per gallon |
| `test_many_identical_stations_give_one_stop` | 200 identical stations |
| `test_a_coast_to_coast_route_with_5000_stations_plans_fast` | 5,000 stations in under 2 s |

## 5. Chaos: garbage in, failing world (`routing/tests/test_route_api_chaos.py`)

Rule: every response is a 200 plan or a deliberate problem+json error. **Never a 500.**

| Test | Proves |
|---|---|
| `test_nasty_strings_never_crash_the_api` (19) | SQL and HTML injection, control bytes, emoji, `NaN`, `inf`, 200-char names |
| `test_random_text_never_crashes_the_api` | 150 random Unicode start/finish pairs per run |
| `test_random_coordinates_never_crash_the_api` | 100 random points anywhere on Earth |
| `test_odd_query_strings_never_crash_the_api` (7) | Missing, repeated, extra and broken parameters |
| `test_any_osrm_failure_becomes_a_clear_error` (14) | Refused, timed out, dropped connections; truncated, binary or empty bodies; 301 / 403 / 429 / 500 / 503 |
| `test_any_nominatim_failure_becomes_a_clear_error` (6) | Same for the geocoder |
| `test_many_parallel_identical_requests_share_one_routing_call` | 48 identical requests across 16 threads: one OSRM call, the same answer for all |

Bugs these tests found and fixed: a long detour hiding a near station; `?format=xml` returning 404; unreadable geocoder replies returning 500.
