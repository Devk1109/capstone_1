"""Optional image-to-basemap visual feature matching.

The caller supplies a rendered satellite basemap reference and its geographic
extent. SIFT and contour-restricted ORB correspondences are combined, then
RANSAC rejects bad matches. A piecewise-affine mesh lets local image regions
stretch or compress independently. Border control points keep the swath edges
tied to a coarse projective fit. This unit has no effect on the normal pipeline.
"""

from __future__ import annotations

from dataclasses import dataclass
import math

import cv2
import numpy as np


@dataclass(frozen=True)
class VisualMatchResult:
    overlay_rgba: np.ndarray
    inlier_count: int
    match_count: int
    inlier_ratio: float
    projected_corners: tuple[tuple[float, float], ...]


class VisualFeatureGeoreferencer:
    """Match image contours and texture, then locally warp to basemap pixels."""

    def __init__(self, *, minimum_matches: int = 6, ratio_threshold: float = 0.72) -> None:
        self.minimum_matches = minimum_matches
        self.ratio_threshold = ratio_threshold

    def match(
        self,
        source_rgb: np.ndarray,
        reference_rgb: np.ndarray,
        *,
        minimum_inlier_ratio: float = 0.06,
    ) -> VisualMatchResult:
        if source_rgb.ndim != 3 or reference_rgb.ndim != 3:
            raise ValueError("Source and basemap images must be RGB images.")
        source_gray = cv2.cvtColor(source_rgb, cv2.COLOR_RGB2GRAY)
        reference_gray = cv2.cvtColor(reference_rgb, cv2.COLOR_RGB2GRAY)
        source_candidates, reference_candidates = self._texture_matches(source_gray, reference_gray)
        contour_source, contour_reference = self._contour_matches(source_gray, reference_gray)
        if len(contour_source):
            source_candidates = np.vstack((source_candidates, contour_source))
            reference_candidates = np.vstack((reference_candidates, contour_reference))
        if len(source_candidates) < self.minimum_matches:
            raise ValueError(
                f"Only {len(source_candidates)} texture/contour matches; "
                f"need at least {self.minimum_matches}."
            )

        source_points = source_candidates.reshape(-1, 1, 2).astype(np.float32)
        reference_points = reference_candidates.reshape(-1, 1, 2).astype(np.float32)
        homography, inlier_mask = cv2.findHomography(source_points, reference_points, cv2.RANSAC, 5.0)
        if homography is None or inlier_mask is None:
            raise ValueError("Feature matches did not produce a stable projective transform.")
        inlier_count = int(inlier_mask.sum())
        inlier_ratio = inlier_count / len(source_candidates)
        if inlier_count < self.minimum_matches or inlier_ratio < minimum_inlier_ratio:
            raise ValueError(
                f"Visual match was not reliable ({inlier_count}/{len(source_candidates)} inliers, "
                f"{inlier_ratio:.0%}); need at least {minimum_inlier_ratio:.0%} inliers."
            )

        source_height, source_width = source_rgb.shape[:2]
        reference_height, reference_width = reference_rgb.shape[:2]
        corners = np.float32(
            [[0, 0], [source_width - 1, 0], [source_width - 1, source_height - 1], [0, source_height - 1]]
        ).reshape(-1, 1, 2)
        mapped_corners = cv2.perspectiveTransform(corners, homography).reshape(-1, 2)
        if not np.isfinite(mapped_corners).all():
            raise ValueError("Visual transform produced invalid image corners.")
        if np.any(mapped_corners[:, 0] < -reference_width) or np.any(mapped_corners[:, 0] > 2 * reference_width):
            raise ValueError("Visual transform places the image outside the visible basemap region.")
        if np.any(mapped_corners[:, 1] < -reference_height) or np.any(mapped_corners[:, 1] > 2 * reference_height):
            raise ValueError("Visual transform places the image outside the visible basemap region.")

        inlier_selector = inlier_mask.ravel().astype(bool)
        inlier_source = source_points.reshape(-1, 2)[inlier_selector]
        inlier_reference = reference_points.reshape(-1, 2)[inlier_selector]
        source_coverage = self._hull_coverage(inlier_source, source_rgb.shape[1], source_rgb.shape[0])
        reference_coverage = self._hull_coverage(
            inlier_reference, reference_rgb.shape[1], reference_rgb.shape[0]
        )
        if source_coverage < 0.01 or reference_coverage < 0.001:
            raise ValueError(
                "Visual inliers are too tightly clustered to fit the whole image "
                f"(source coverage {source_coverage:.2%}, map coverage {reference_coverage:.2%})."
            )
        overlay = self._piecewise_affine_warp(
            source_rgb,
            (reference_width, reference_height),
            inlier_source,
            inlier_reference,
            homography,
        )
        corners_tuple = tuple((float(point[0]), float(point[1])) for point in mapped_corners)
        return VisualMatchResult(overlay, inlier_count, len(source_candidates), inlier_ratio, corners_tuple)

    def _texture_matches(
        self, source_gray: np.ndarray, reference_gray: np.ndarray
    ) -> tuple[np.ndarray, np.ndarray]:
        """Collect SIFT matches from image texture, independent of contours."""
        detector = cv2.SIFT_create(nfeatures=6000) if hasattr(cv2, "SIFT_create") else cv2.ORB_create(nfeatures=8000)
        source_keypoints, source_descriptors = detector.detectAndCompute(source_gray, None)
        reference_keypoints, reference_descriptors = detector.detectAndCompute(reference_gray, None)
        if source_descriptors is None or reference_descriptors is None:
            empty = np.empty((0, 2), dtype=np.float32)
            return empty, empty

        norm = cv2.NORM_L2 if hasattr(cv2, "SIFT_create") else cv2.NORM_HAMMING
        return self._ratio_test_matches(
            source_keypoints,
            reference_keypoints,
            source_descriptors,
            reference_descriptors,
            norm,
            self.ratio_threshold,
        )

    def _contour_matches(
        self, source_gray: np.ndarray, reference_gray: np.ndarray
    ) -> tuple[np.ndarray, np.ndarray]:
        """Detect contours in both images and match ORB features around them."""
        source_mask = self._contour_feature_mask(source_gray)
        reference_mask = self._contour_feature_mask(reference_gray)
        orb = cv2.ORB_create(
            nfeatures=6000,
            scaleFactor=1.2,
            nlevels=8,
            edgeThreshold=15,
            patchSize=31,
            fastThreshold=9,
        )
        source_keypoints, source_descriptors = orb.detectAndCompute(source_gray, source_mask)
        reference_keypoints, reference_descriptors = orb.detectAndCompute(reference_gray, reference_mask)
        if source_descriptors is None or reference_descriptors is None:
            empty = np.empty((0, 2), dtype=np.float32)
            return empty, empty
        return self._ratio_test_matches(
            source_keypoints,
            reference_keypoints,
            source_descriptors,
            reference_descriptors,
            cv2.NORM_HAMMING,
            0.80,
        )

    @staticmethod
    def _contour_feature_mask(gray: np.ndarray) -> np.ndarray:
        """Build an ORB mask around substantial Canny contours."""
        enhanced = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(gray)
        blurred = cv2.GaussianBlur(enhanced, (5, 5), 0)
        median = float(np.median(blurred))
        lower = int(max(15, 0.66 * median))
        upper = int(min(250, max(lower + 30, 1.33 * median)))
        edges = cv2.Canny(blurred, lower, upper, L2gradient=True)
        contours, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        mask = np.zeros_like(edges)
        minimum_perimeter = max(24.0, 0.012 * min(gray.shape[:2]))
        substantial = [
            contour
            for contour in contours
            if cv2.arcLength(contour, closed=False) >= minimum_perimeter
        ]
        if substantial:
            cv2.drawContours(mask, substantial, -1, 255, thickness=1)
        else:
            mask = edges
        # Let ORB sample texture on both sides of each detected contour.
        return cv2.dilate(mask, np.ones((7, 7), dtype=np.uint8), iterations=1)

    @staticmethod
    def _ratio_test_matches(
        source_keypoints,
        reference_keypoints,
        source_descriptors: np.ndarray,
        reference_descriptors: np.ndarray,
        norm: int,
        threshold: float,
    ) -> tuple[np.ndarray, np.ndarray]:
        matcher = cv2.BFMatcher(norm)
        pairs = matcher.knnMatch(source_descriptors, reference_descriptors, k=2)
        good = [pair[0] for pair in pairs if len(pair) == 2 and pair[0].distance < threshold * pair[1].distance]
        source_points = np.float32([source_keypoints[item.queryIdx].pt for item in good]).reshape(-1, 2)
        reference_points = np.float32([reference_keypoints[item.trainIdx].pt for item in good]).reshape(-1, 2)
        return source_points, reference_points

    def _piecewise_affine_warp(
        self,
        source_rgb: np.ndarray,
        output_size: tuple[int, int],
        matched_source: np.ndarray,
        matched_reference: np.ndarray,
        fallback_homography: np.ndarray,
    ) -> np.ndarray:
        """Warp each mesh triangle independently using local feature matches."""
        source_height, source_width = source_rgb.shape[:2]
        output_width, output_height = output_size
        if len(matched_source) > 800:
            selected = np.linspace(0, len(matched_source) - 1, 800, dtype=np.int32)
            matched_source = matched_source[selected]
            matched_reference = matched_reference[selected]

        # Add tied-down edge points. Their destinations follow the robust
        # global fit, while interior vertices follow the local feature matches.
        edge_points = []
        edge_steps = 12
        for fraction in np.linspace(0.0, 1.0, edge_steps + 1):
            x = fraction * (source_width - 1)
            y = fraction * (source_height - 1)
            edge_points.extend(((x, 0.0), (x, source_height - 1.0)))
            if 0.0 < fraction < 1.0:
                edge_points.extend(((0.0, y), (source_width - 1.0, y)))
        edge_source = np.asarray(edge_points, dtype=np.float32)
        edge_reference = cv2.perspectiveTransform(
            edge_source.reshape(-1, 1, 2), fallback_homography
        ).reshape(-1, 2)

        # Keep the first control for near-duplicate source positions; feature
        # matches are inserted first so the fixed border cannot override them.
        controls: dict[tuple[int, int], tuple[np.ndarray, np.ndarray]] = {}
        for source_point, reference_point in zip(matched_source, matched_reference):
            key = (round(float(source_point[0]) * 10), round(float(source_point[1]) * 10))
            controls.setdefault(key, (source_point.astype(np.float32), reference_point.astype(np.float32)))
        for source_point, reference_point in zip(edge_source, edge_reference):
            key = (round(float(source_point[0]) * 10), round(float(source_point[1]) * 10))
            controls.setdefault(key, (source_point, reference_point.astype(np.float32)))

        source_vertices = np.asarray([pair[0] for pair in controls.values()], dtype=np.float32)
        reference_vertices = np.asarray([pair[1] for pair in controls.values()], dtype=np.float32)
        if len(source_vertices) < 4:
            raise ValueError("Not enough distinct image controls to build a local warp mesh.")

        subdivision = cv2.Subdiv2D((0, 0, source_width, source_height))
        for point in source_vertices:
            x = float(np.clip(point[0], 0, source_width - 1e-3))
            y = float(np.clip(point[1], 0, source_height - 1e-3))
            try:
                subdivision.insert((x, y))
            except cv2.error:
                continue

        triangles = subdivision.getTriangleList().reshape(-1, 3, 2)
        overlay_rgb = np.zeros((output_height, output_width, 3), dtype=np.uint8)
        alpha = np.zeros((output_height, output_width), dtype=np.uint8)
        used_triangles = 0
        for source_triangle in triangles:
            vertex_ids = []
            for triangle_point in source_triangle:
                distances = np.linalg.norm(source_vertices - triangle_point, axis=1)
                vertex_id = int(np.argmin(distances))
                if distances[vertex_id] > 0.08:
                    vertex_ids = []
                    break
                vertex_ids.append(vertex_id)
            if len(set(vertex_ids)) != 3:
                continue

            source_triangle = source_vertices[vertex_ids]
            reference_triangle = reference_vertices[vertex_ids]
            source_area = self._signed_area(source_triangle)
            reference_area = self._signed_area(reference_triangle)
            if abs(source_area) < 0.5 or abs(reference_area) < 0.5 or source_area * reference_area <= 0:
                continue

            sx0 = max(0, int(np.floor(source_triangle[:, 0].min())))
            sy0 = max(0, int(np.floor(source_triangle[:, 1].min())))
            sx1 = min(source_width, int(np.ceil(source_triangle[:, 0].max())) + 1)
            sy1 = min(source_height, int(np.ceil(source_triangle[:, 1].max())) + 1)
            dx0 = max(0, int(np.floor(reference_triangle[:, 0].min())))
            dy0 = max(0, int(np.floor(reference_triangle[:, 1].min())))
            dx1 = min(output_width, int(np.ceil(reference_triangle[:, 0].max())) + 1)
            dy1 = min(output_height, int(np.ceil(reference_triangle[:, 1].max())) + 1)
            if sx1 <= sx0 or sy1 <= sy0 or dx1 <= dx0 or dy1 <= dy0:
                continue

            local_source = source_triangle - np.array([sx0, sy0], dtype=np.float32)
            local_reference = reference_triangle - np.array([dx0, dy0], dtype=np.float32)
            affine = cv2.getAffineTransform(local_source, local_reference)
            warped = cv2.warpAffine(
                source_rgb[sy0:sy1, sx0:sx1],
                affine,
                (dx1 - dx0, dy1 - dy0),
                flags=cv2.INTER_LINEAR,
                borderMode=cv2.BORDER_CONSTANT,
            )
            triangle_mask = np.zeros((dy1 - dy0, dx1 - dx0), dtype=np.uint8)
            cv2.fillConvexPoly(
                triangle_mask,
                np.rint(local_reference).astype(np.int32),
                255,
                lineType=cv2.LINE_AA,
            )
            region = np.s_[dy0:dy1, dx0:dx1]
            overlay_rgb[region][triangle_mask > 0] = warped[triangle_mask > 0]
            alpha[region] = np.maximum(alpha[region], triangle_mask)
            used_triangles += 1

        if used_triangles == 0 or not np.any(alpha):
            raise ValueError("Feature matches could not form a usable local warp.")
        return np.dstack((overlay_rgb, alpha))

    @staticmethod
    def _signed_area(triangle: np.ndarray) -> float:
        first, second, third = triangle
        return float(
            (second[0] - first[0]) * (third[1] - first[1])
            - (second[1] - first[1]) * (third[0] - first[0])
        )

    @staticmethod
    def _hull_coverage(points: np.ndarray, width: int, height: int) -> float:
        """Fraction of an image covered by the convex hull of match points."""
        if len(points) < 3:
            return 0.0
        hull = cv2.convexHull(np.asarray(points, dtype=np.float32))
        return float(cv2.contourArea(hull)) / max(1.0, float(width * height))

    @staticmethod
    def reference_bounds(
        bounds: dict[str, float], width: int, height: int
    ) -> dict[str, float]:
        """Translate viewport pixel positions into Web Mercator coordinates."""
        south, north = float(bounds["south"]), float(bounds["north"])
        west, east = float(bounds["west"]), float(bounds["east"])
        if width <= 0 or height <= 0 or not south < north or not west < east:
            raise ValueError("The basemap viewport bounds are invalid.")
        radius = 6_378_137.0
        mercator_y = lambda latitude: radius * math.log(
            math.tan(math.pi / 4 + math.radians(max(-85.05112878, min(85.05112878, latitude))) / 2)
        )
        return {
            "west_x": radius * math.radians(west),
            "east_x": radius * math.radians(east),
            "south_y": mercator_y(south),
            "north_y": mercator_y(north),
        }
