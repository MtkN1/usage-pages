"""A minimal client for storing one blob per tag in an OCI registry such as GHCR."""

from __future__ import annotations

import hashlib
from typing import Annotated

import httpx2
from pydantic import BaseModel, ConfigDict, Field

MANIFEST_TYPE = "application/vnd.oci.image.manifest.v1+json"
EMPTY_TYPE = "application/vnd.oci.empty.v1+json"


class Descriptor(BaseModel):
    model_config = ConfigDict(validate_by_name=True, validate_by_alias=True)

    media_type: Annotated[str, Field(alias="mediaType")]
    digest: str
    size: int


class Manifest(BaseModel):
    model_config = ConfigDict(validate_by_name=True, validate_by_alias=True)

    schema_version: Annotated[int, Field(alias="schemaVersion")] = 2
    media_type: Annotated[str, Field(alias="mediaType")] = MANIFEST_TYPE
    artifact_type: Annotated[str | None, Field(alias="artifactType")] = None
    config: Descriptor
    layers: list[Descriptor]
    annotations: dict[str, str] = {}


class Registry:
    """The artifacts of one package. `name` is `owner/package` in lower case."""

    def __init__(
        self, http: httpx2.Client, name: str, *, source: str, artifact_type: str
    ) -> None:
        self._http = http
        self._name = name
        self._source = source
        self._artifact_type = artifact_type

    def log_in(self, username: str, password: str) -> None:
        """Exchange a GitHub token for a short-lived registry token."""
        response = self._http.get(
            "/token",
            params={
                "service": self._http.base_url.host,
                "scope": f"repository:{self._name}:pull,push",
            },
            auth=(username, password),
        ).raise_for_status()
        self._http.headers["Authorization"] = f"Bearer {response.json()['token']}"

    def pull(self, tag: str) -> bytes | None:
        """Return the content of a tag, or None if it was never pushed."""
        response = self._http.get(
            f"/v2/{self._name}/manifests/{tag}", headers={"Accept": MANIFEST_TYPE}
        )
        if response.status_code == httpx2.codes.NOT_FOUND:
            return None
        manifest = Manifest.model_validate_json(response.raise_for_status().content)
        digest = manifest.layers[0].digest
        blob = self._http.get(
            f"/v2/{self._name}/blobs/{digest}", follow_redirects=True
        ).raise_for_status()
        if _digest(blob.content) != digest:
            raise ValueError(f"the content of {tag} does not match its digest")
        return blob.content

    def push(self, tag: str, content: bytes) -> None:
        manifest = Manifest(
            artifact_type=self._artifact_type,
            config=self._push_blob(b"{}", EMPTY_TYPE),
            layers=[self._push_blob(content, self._artifact_type)],
            # Links the package to the repository, which grants its workflows access.
            annotations={"org.opencontainers.image.source": self._source},
        )
        self._http.put(
            f"/v2/{self._name}/manifests/{tag}",
            content=manifest.model_dump_json(by_alias=True).encode(),
            headers={"Content-Type": MANIFEST_TYPE},
        ).raise_for_status()

    def _push_blob(self, content: bytes, media_type: str) -> Descriptor:
        digest = _digest(content)
        if not self._http.head(f"/v2/{self._name}/blobs/{digest}").is_success:
            upload = self._http.post(
                f"/v2/{self._name}/blobs/uploads/"
            ).raise_for_status()
            location = httpx2.URL(upload.headers["Location"])
            self._http.put(
                location.copy_merge_params({"digest": digest}),
                content=content,
                headers={"Content-Type": "application/octet-stream"},
            ).raise_for_status()
        return Descriptor(media_type=media_type, digest=digest, size=len(content))


def _digest(content: bytes) -> str:
    return "sha256:" + hashlib.sha256(content).hexdigest()
