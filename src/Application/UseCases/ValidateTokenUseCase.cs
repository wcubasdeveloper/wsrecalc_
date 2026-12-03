using Application.Abstractions;
using Domain.Entities;
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace Application.UseCases
{
    public sealed class ValidateTokenUseCase
    {
        private readonly ITokenRepository _repository;

        public ValidateTokenUseCase(ITokenRepository repository)
        {
            _repository = repository;
        }

        public async Task<Token> ExecuteAsync(string token, CancellationToken ct)
        {
            var entity = await _repository.GetByValueAsync(token, ct);
            //return entity != null && entity.IsActive;
            return entity;
        }
    }
}
