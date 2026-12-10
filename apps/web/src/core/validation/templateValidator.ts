import type { ValidationIssue } from "../types/templates";

function matchesType(value: unknown, expectedType: string): boolean {
  if (expectedType === "string") return typeof value === "string";
  if (expectedType === "integer") return typeof value === "number" && Number.isInteger(value);
  if (expectedType === "number") return typeof value === "number" && Number.isFinite(value);
  if (expectedType === "boolean") return typeof value === "boolean";
  if (expectedType === "array") return Array.isArray(value);
  if (expectedType === "object") {
    return typeof value === "object" && value !== null && !Array.isArray(value);
  }
  return true;
}

function validateNode(
  schema: Record<string, unknown>,
  value: unknown,
  path: string,
  issues: ValidationIssue[],
): void {
  const expectedType = schema.type;
  if (typeof expectedType === "string" && !matchesType(value, expectedType)) {
    issues.push({
      path,
      code: "validation.type_mismatch",
      message: `Expected ${expectedType}`,
    });
    return;
  }

  const allowedEnum = schema.enum;
  if (Array.isArray(allowedEnum) && !allowedEnum.includes(value)) {
    issues.push({
      path,
      code: "validation.enum_mismatch",
      message: `Value must be one of [${allowedEnum.join(", ")}]`,
    });
    return;
  }

  if (typeof value === "string") {
    if (typeof schema.minLength === "number" && value.length < schema.minLength) {
      issues.push({
        path,
        code: "validation.min_length",
        message: `Must be at least ${schema.minLength} characters`,
      });
    }
    if (typeof schema.maxLength === "number" && value.length > schema.maxLength) {
      issues.push({
        path,
        code: "validation.max_length",
        message: `Must be at most ${schema.maxLength} characters`,
      });
    }
  }

  if (Array.isArray(value)) {
    if (typeof schema.minItems === "number" && value.length < schema.minItems) {
      issues.push({
        path,
        code: "validation.min_items",
        message: `Must contain at least ${schema.minItems} item(s)`,
      });
    }
    if (schema.items && typeof schema.items === "object" && !Array.isArray(schema.items)) {
      const itemSchema = schema.items as Record<string, unknown>;
      value.forEach((elem, idx) => validateNode(itemSchema, elem, `${path}[${idx}]`, issues));
    }
  }

  if (typeof value === "object" && value !== null && !Array.isArray(value)) {
    const record = value as Record<string, unknown>;
    if (Array.isArray(schema.required)) {
      const sortedReq = schema.required.filter((k): k is string => typeof k === "string").sort();
      for (const reqKey of sortedReq) {
        const fieldVal = record[reqKey];
        if (fieldVal === undefined || fieldVal === null || fieldVal === "") {
          issues.push({
            path: `${path}.${reqKey}`,
            code: "validation.required",
            message: `Field '${reqKey}' is required`,
          });
        }
      }
    }
    if (schema.properties && typeof schema.properties === "object" && !Array.isArray(schema.properties)) {
      const properties = schema.properties as Record<string, unknown>;
      for (const propKey of Object.keys(properties).sort()) {
        const propSchema = properties[propKey];
        const fieldVal = record[propKey];
        if (fieldVal === undefined || fieldVal === null || fieldVal === "") continue;
        if (propSchema && typeof propSchema === "object" && !Array.isArray(propSchema)) {
          validateNode(propSchema as Record<string, unknown>, fieldVal, `${path}.${propKey}`, issues);
        }
      }
    }
  }
}

/** Mirrors packages/contracts/templates.py so UI and API emit identical field paths. */
export function validateSampleClientSide(
  inputSchema: Record<string, unknown>,
  annotationSchema: Record<string, unknown>,
  inputPayload: Record<string, unknown>,
  annotationPayload?: Record<string, unknown>,
): ValidationIssue[] {
  const issues: ValidationIssue[] = [];
  validateNode(inputSchema, inputPayload, "input", issues);
  if (annotationPayload !== undefined) {
    validateNode(annotationSchema, annotationPayload, "annotation", issues);
  }
  return issues;
}
