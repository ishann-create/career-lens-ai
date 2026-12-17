import type { z } from 'zod'
import { loginSchema, registrationSchema } from '../lib/authValidation'

export type LoginFormValues = z.input<typeof loginSchema>
export type RegistrationFormValues = z.input<typeof registrationSchema>
