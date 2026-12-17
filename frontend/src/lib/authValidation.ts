import { z } from 'zod'

export const AUTH_NAME_MAX_LENGTH = 150
export const AUTH_EMAIL_MAX_LENGTH = 320
export const AUTH_PASSWORD_MIN_LENGTH = 15
export const AUTH_PASSWORD_MAX_LENGTH = 128

const emailSchema = z
  .string()
  .trim()
  .max(AUTH_EMAIL_MAX_LENGTH, 'Email address must be 320 characters or fewer.')
  .email('Enter a valid email address.')

export const loginSchema = z.object({
  email: emailSchema,
  // The backend login schema accepts 1–128 characters. Registration policy is
  // intentionally not applied to existing passwords during sign-in.
  password: z
    .string()
    .min(1, 'Enter your password.')
    .max(AUTH_PASSWORD_MAX_LENGTH, 'Password must be 128 characters or fewer.'),
})

export const registrationSchema = z
  .object({
    fullName: z
      .string()
      .trim()
      .min(1, 'Enter your full name.')
      .max(AUTH_NAME_MAX_LENGTH, 'Name must be 150 characters or fewer.'),
    email: emailSchema,
    password: z
      .string()
      .min(AUTH_PASSWORD_MIN_LENGTH, 'Password must be at least 15 characters.')
      .max(AUTH_PASSWORD_MAX_LENGTH, 'Password must be 128 characters or fewer.'),
    confirmPassword: z.string().min(1, 'Confirm your password.'),
  })
  .refine((values) => values.password === values.confirmPassword, {
    message: 'Passwords do not match.',
    path: ['confirmPassword'],
  })
