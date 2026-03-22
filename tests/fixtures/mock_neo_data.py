"""
Mock NASA API response data for testing.

Contains realistic data modeled on actual NASA CNEOS Fireball API
and SBDB Close-Approach Data API responses.
"""

# Realistic NASA CNEOS Fireball API response
# Based on actual API format from https://ssd-api.jpl.nasa.gov/doc/fireball.html
MOCK_CNEOS_FIREBALL_RESPONSE = {
    "signature": {"source": "NASA/JPL Fireball Data API", "version": "1.0"},
    "count": "5",
    "fields": [
        "date", "energy", "impact-e", "lat", "lat-dir",
        "lon", "lon-dir", "alt", "vel"
    ],
    "data": [
        # 2026-03-20: Bright fireball over Nevada (visible from site)
        ["2026-03-20 03:45:12", "8.2", "0.21", "38.7", "N", "116.5", "W", "42.0", "18.3"],
        # 2026-03-19: Medium fireball over Pacific (far from site)
        ["2026-03-19 14:22:08", "2.1", "0.054", "22.3", "N", "155.8", "W", "68.0", "25.1"],
        # 2026-03-18: Small fireball over Siberia
        ["2026-03-18 08:11:45", "0.5", "0.013", "62.1", "N", "94.3", "E", "38.0", "14.7"],
        # 2026-03-17: Bright fireball over Arizona (visible from Nevada)
        ["2026-03-17 05:03:22", "12.6", "0.32", "34.2", "N", "111.8", "W", "28.0", "16.2"],
        # 2026-03-15: Fireball with no location data
        ["2026-03-15 22:18:00", "1.8", "0.046", None, None, None, None, "55.0", "22.0"],
    ]
}

# Empty response (no fireballs in period)
MOCK_CNEOS_EMPTY_RESPONSE = {
    "signature": {"source": "NASA/JPL Fireball Data API", "version": "1.0"},
    "count": "0",
    "fields": ["date", "energy", "impact-e", "lat", "lat-dir", "lon", "lon-dir", "alt", "vel"],
    "data": []
}


# Realistic NASA SBDB Close-Approach Data API response
# Based on actual API format from https://ssd-api.jpl.nasa.gov/doc/cad.html
MOCK_CAD_RESPONSE = {
    "signature": {"source": "NASA/JPL SBDB Close Approach Data API", "version": "1.5"},
    "count": "6",
    "fields": [
        "des", "orbit_id", "jd", "cd", "dist", "dist_min", "dist_max",
        "v_rel", "v_inf", "t_sigma_f", "h", "diameter", "diameter_sigma",
        "fullname"
    ],
    "data": [
        # Very close approach - small asteroid
        [
            "2026 FG3", "12", "2460826.1042",
            "2026-Mar-22 14:30", "0.00234", "0.00201", "0.00267",
            "8.42", "7.91", "< 00:01", "28.1", None, None,
            "2026 FG3"
        ],
        # Notable approach - medium asteroid
        [
            "2024 YR14", "45", "2460826.5833",
            "2026-Mar-22 02:00", "0.00891", "0.00856", "0.00926",
            "12.34", "11.88", "< 00:01", "24.5", None, None,
            "2024 YR14"
        ],
        # Routine approach - large distance
        [
            "99942 Apophis", "203", "2460827.2500",
            "2026-Mar-23 18:00", "0.04123", "0.04100", "0.04146",
            "5.87", "4.92", "< 00:01", "19.7", None, None,
            "99942 Apophis (2004 MN4)"
        ],
        # Close approach with diameter data
        [
            "2023 BU", "8", "2460825.7500",
            "2026-Mar-21 06:00", "0.00512", "0.00489", "0.00535",
            "9.73", "9.21", "< 00:01", "32.1", None, None,
            "2023 BU"
        ],
        # PHA candidate (bright H, close)
        [
            "2015 TB145", "34", "2460826.8333",
            "2026-Mar-22 08:00", "0.03321", "0.03300", "0.03342",
            "15.23", "14.87", "< 00:01", "20.1", None, None,
            "2015 TB145"
        ],
        # Very small, very close
        [
            "2026 FA", "3", "2460825.9167",
            "2026-Mar-21 10:00", "0.00098", "0.00067", "0.00129",
            "6.12", "5.43", "00:12", "30.5", None, None,
            "2026 FA"
        ],
    ]
}

# CAD response with diameter fields populated
MOCK_CAD_WITH_DIAMETER = {
    "signature": {"source": "NASA/JPL SBDB Close Approach Data API", "version": "1.5"},
    "count": "2",
    "fields": [
        "des", "orbit_id", "jd", "cd", "dist", "dist_min", "dist_max",
        "v_rel", "v_inf", "t_sigma_f", "h",
        "diameter_min", "diameter_max",
        "fullname"
    ],
    "data": [
        [
            "2026 AB1", "5", "2460826.5000",
            "2026-Mar-22 00:00", "0.01234", "0.01200", "0.01268",
            "11.5", "10.9", "< 00:01", "25.0",
            "0.025", "0.056",
            "2026 AB1"
        ],
        [
            "2026 CD2", "8", "2460827.0000",
            "2026-Mar-22 12:00", "0.00567", "0.00534", "0.00600",
            "7.8", "7.1", "< 00:01", "22.0",
            "0.100", "0.224",
            "2026 CD2"
        ],
    ]
}

# Empty CAD response
MOCK_CAD_EMPTY_RESPONSE = {
    "signature": {"source": "NASA/JPL SBDB Close Approach Data API", "version": "1.5"},
    "count": "0",
    "fields": [
        "des", "orbit_id", "jd", "cd", "dist", "dist_min", "dist_max",
        "v_rel", "v_inf", "t_sigma_f", "h"
    ],
    "data": []
}

# Malformed responses for error handling tests
MOCK_MALFORMED_RESPONSE = {"error": "bad request"}
MOCK_MISSING_FIELDS = {"data": [["foo", "bar"]]}
MOCK_EMPTY_OBJECT = {}
