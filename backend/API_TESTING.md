# Video2Reality AI — Backend API Testing Guide

Base URL: `http://127.0.0.1:3000/api`

Use **Postman**, **Thunder Client**, or `curl` to test all endpoints.

---

## 1. Health Check (Public)

### `GET /api/health`
- **Auth:** None
- **200 OK:**
```json
{
  "status": "ok",
  "service": "video2reality-backend",
  "dependencies": {
    "mongodb": { "status": "connected", "readyState": 1, "error": null },
    "aiService": { "status": "healthy", "computeMode": "cpu" }
  }
}
```

---

## 2. Authentication

### `POST /api/auth/register`
- **Auth:** None
- **Body (`application/json`):**
```json
{
  "name": "Jane Doe",
  "email": "jane@example.com",
  "password": "StrongPassword123!"
}
```
- **201 Created:** Returns `{ "token": "<jwt>", "user": { "id": "...", "name": "...", "email": "...", "createdAt": "..." } }`
- **409 Conflict:** `{ "error": "Email is already registered" }`

### `POST /api/auth/login`
- **Auth:** None
- **Body (`application/json`):**
```json
{
  "email": "jane@example.com",
  "password": "StrongPassword123!"
}
```
- **200 OK:** Returns `{ "token": "<jwt>", "user": { ... } }`
- **401 Unauthorized:** `{ "error": "Invalid email or password" }`

### `GET /api/auth/me`
- **Auth:** `Authorization: Bearer <token>`
- **200 OK:** Returns `{ "user": { ... } }`
- **401 Unauthorized:** `{ "error": "Authorization token missing" }`

---

## 3. Projects & Video Upload (Protected)

All `/api/projects/*` endpoints require header:
`Authorization: Bearer <token>`

### `POST /api/projects/upload`
- **Content-Type:** `multipart/form-data`
- **Form Fields:**
  - `video` (File): `.mp4`, `.mov`, `.avi`, `.mkv`, or `.webm` (max `500 MB`)
  - `projectName` (Text): `Sneaker Scan`
  - `processingMode` (Text): `object` or `scene`
- **201 Created:**
```json
{
  "project": {
    "_id": "...",
    "userId": "...",
    "projectName": "Sneaker Scan",
    "processingMode": "object",
    "status": "uploaded",
    "progress": 0,
    "inputVideo": {
      "originalName": "shoe.mp4",
      "storedName": "17960...-uuid.mp4",
      "relativePath": "uploads/17960...-uuid.mp4",
      "mimeType": "video/mp4",
      "sizeBytes": 123456
    }
  },
  "job": {
    "id": "...",
    "jobId": "job_...",
    "status": "queued",
    "currentStage": "uploaded",
    "progress": 0
  }
}
```
- **Errors:** `400` (missing/invalid file or fields), `401` (no/invalid JWT), `413` (> 500 MB)

### `GET /api/projects`
- **Optional Query Params:** `?status=uploaded&processingMode=object`
- **200 OK:** `{ "count": 2, "projects": [ ... ] }` (sorted newest first)

### `GET /api/projects/:id`
- **200 OK:** `{ "project": { ... }, "latestJob": { ... } }`
- **400 Bad Request:** Invalid ObjectId format
- **404 Not Found:** Project missing or owned by another user

### `PATCH /api/projects/:id`
- **Body (`application/json`):** `{ "projectName": "Updated Project Name" }`
- **200 OK:** `{ "project": { ... } }`
- **400 Bad Request:** Attempting to update protected fields (`status`, `userId`, etc.)
- **404 Not Found:** Project missing or owned by another user

### `DELETE /api/projects/:id`
- **200 OK:** `{ "message": "Project deleted successfully", "deletedProjectId": "..." }`
- **404 Not Found:** Project missing or owned by another user
