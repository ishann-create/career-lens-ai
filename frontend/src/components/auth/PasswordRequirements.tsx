import { Circle, CircleCheck } from 'lucide-react'
import { AUTH_PASSWORD_MAX_LENGTH, AUTH_PASSWORD_MIN_LENGTH } from '../../lib/authValidation'

interface PasswordRequirementsProps {
  value: string
}

export function PasswordRequirements({ value }: PasswordRequirementsProps) {
  const requirements = [
    {
      label: `At least ${AUTH_PASSWORD_MIN_LENGTH} characters`,
      satisfied: value.length >= AUTH_PASSWORD_MIN_LENGTH,
    },
    {
      label: `No more than ${AUTH_PASSWORD_MAX_LENGTH} characters`,
      satisfied: value.length > 0 && value.length <= AUTH_PASSWORD_MAX_LENGTH,
    },
  ]

  return (
    <ul id="password-requirements" aria-label="Password requirements" className="mt-2 grid gap-1.5">
      {requirements.map(({ label, satisfied }) => {
        const Icon = satisfied ? CircleCheck : Circle
        return (
          <li
            key={label}
            className={`flex items-center gap-2 text-xs leading-5 ${satisfied ? 'text-[#047857]' : 'text-[#71717a]'}`}
          >
            <Icon aria-hidden="true" className="size-3.5 shrink-0" />
            <span>{label}</span>
          </li>
        )
      })}
    </ul>
  )
}
